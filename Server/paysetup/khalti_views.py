import requests
import logging

from django.shortcuts import render, get_object_or_404, redirect
from django.conf import settings
from django.views import View

from .models import Order, Payment

logger = logging.getLogger(__name__)

KHALTI_HEADERS = {
    "Authorization": f"Key {settings.KHALTI_SECRET_KEY}",
    "Content-Type": "application/json",
}


class KhaltiInitiateView(View):
    """
    Calls Khalti's initiate API from the server and redirects the user to Khalti.
    """

    def get(self, request, order_id):
        order = get_object_or_404(Order, order_id=order_id)

        return_url = request.build_absolute_uri("/paysetup/khalti/callback/")

        payload = {
            "return_url": return_url,
            "website_url": request.build_absolute_uri("/"),
            "amount": int(order.amount * 100),   # Khalti uses paisa (1 Rs = 100 paisa)
            "purchase_order_id": str(order.order_id),
            "purchase_order_name": order.product_name,
        }

        try:
            response = requests.post(
                settings.KHALTI_INITIATE_URL,
                json=payload,
                headers=KHALTI_HEADERS,
            )
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as e:
            logger.error(f"Khalti: Initiate request failed - {e}")
            return render(request, "paysetup/failure.html", {"message": "Could not connect to Khalti."})

        pidx = data.get("pidx")
        payment_url = data.get("payment_url")

        if not pidx or not payment_url:
            logger.error(f"Khalti: Unexpected response - {data}")
            return render(request, "paysetup/failure.html", {"message": "Invalid Khalti response."})

        # Save pidx for verification on callback
        payment, _ = Payment.objects.get_or_create(order=order)
        payment.pidx = pidx
        payment.status = 'PENDING'
        payment.save()

        return redirect(payment_url)


class KhaltiCallbackView(View):
    """
    Khalti redirects here after the user completes (or cancels) payment.
    Query params: pidx, txnId, amount, total_amount, mobile, status, purchase_order_id, etc.
    """

    def get(self, request):
        pidx = request.GET.get("pidx")
        status = request.GET.get("status")

        if not pidx:
            return render(request, "paysetup/failure.html", {"message": "Missing payment ID."})

        if status != "Completed":
            # User cancelled or payment failed
            try:
                payment = Payment.objects.get(pidx=pidx)
                payment.status = 'FAILED'
                payment.save()
            except Payment.DoesNotExist:
                pass
            return render(request, "paysetup/failure.html", {"message": f"Payment status: {status}"})

        # --- Verify with Khalti server-to-server (lookup API) ---
        try:
            response = requests.post(
                settings.KHALTI_LOOKUP_URL,
                json={"pidx": pidx},
                headers=KHALTI_HEADERS,
            )
            response.raise_for_status()
            lookup = response.json()
        except requests.RequestException as e:
            logger.error(f"Khalti: Lookup request failed - {e}")
            return render(request, "paysetup/failure.html", {"message": "Could not verify payment."})

        if lookup.get("status") != "Completed":
            logger.warning(f"Khalti: Lookup verification failed for pidx={pidx} - {lookup}")
            return render(request, "paysetup/failure.html", {"message": "Payment verification failed."})

        # Mark the order as paid
        try:
            payment = Payment.objects.get(pidx=pidx)
            payment.status = 'COMPLETED'
            payment.paid_amount = lookup.get("total_amount", 0) / 100   # convert paisa → Rs
            payment.save()

            order = payment.order
            order.is_paid = True
            order.payment_gateway = 'khalti'
            order.save()
        except Payment.DoesNotExist:
            logger.error(f"Khalti: No payment record for pidx={pidx}")
            return render(request, "paysetup/failure.html", {"message": "Order not found."})

        return render(request, "paysetup/success.html", {"order": order, "gateway": "Khalti"})
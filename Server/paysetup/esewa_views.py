import base64
import json
import logging

from django.shortcuts import render, get_object_or_404, redirect
from django.conf import settings
from django.views import View
from django.urls import reverse

from .models import Order, Payment
from .esewa_utils import generate_esewa_signature, generate_transaction_uuid, verify_esewa_payment

logger = logging.getLogger(__name__)


class EsewaInitiateView(View):
    """
    Renders a hidden auto-submit form that sends the user to eSewa.
    Call this view when the user clicks "Pay with eSewa".
    """

    def get(self, request, order_id):
        order = get_object_or_404(Order, order_id=order_id)

        transaction_uuid = generate_transaction_uuid()
        total_amount = str(int(order.amount)) 
        product_code = settings.ESEWA_PRODUCT_CODE

        # eSewa requires signature over exactly these three fields in this order
        signed_string = f"total_amount={total_amount},transaction_uuid={transaction_uuid},product_code={product_code}"
        signature = generate_esewa_signature(signed_string)

        # Save the UUID so we can match it on callback
        payment, _ = Payment.objects.get_or_create(order=order)
        payment.transaction_uuid = transaction_uuid
        payment.status = 'PENDING'
        payment.save()

        context = {
            "esewa_url": settings.ESEWA_PAYMENT_URL,
            "amount": total_amount,
            "tax_amount": "0",
            "total_amount": total_amount,
            "transaction_uuid": transaction_uuid,
            "product_code": product_code,
            "product_service_charge": "0",
            "product_delivery_charge": "0",
            "success_url": request.build_absolute_uri(reverse("esewa_success")),
            "failure_url": request.build_absolute_uri(reverse("esewa_failure")),
            "signed_field_names": "total_amount,transaction_uuid,product_code",
            "signature": signature,
        }
        return render(request, "paysetup/esewa_redirect.html", context)


class EsewaSuccessView(View):
    """
    eSewa redirects here after a successful payment.
    The response data is base64-encoded in the 'data' query param.
    """

    def get(self, request):
        encoded_data = request.GET.get("data")
        if not encoded_data:
            return render(request, "paysetup/failure.html", {"message": "No payment data received."})

        try:
            decoded_bytes = base64.b64decode(encoded_data)
            esewa_response = json.loads(decoded_bytes.decode('utf-8'))
        except Exception as e:
            logger.error(f"eSewa: Failed to decode response - {e}")
            return render(request, "paysetup/failure.html", {"message": "Invalid payment response."})

        transaction_uuid = esewa_response.get("transaction_uuid")
        total_amount = esewa_response.get("total_amount")
        status = esewa_response.get("status")

        if status != "COMPLETE":
            return render(request, "paysetup/failure.html", {"message": f"Payment status: {status}"})

        # --- Verify with eSewa server-to-server ---
        try:
            verification = verify_esewa_payment(
                product_code=settings.ESEWA_PRODUCT_CODE,
                total_amount=total_amount,
                transaction_uuid=transaction_uuid,
            )
        except Exception as e:
            logger.error(f"eSewa: Verification request failed - {e}")
            return render(request, "paysetup/failure.html", {"message": "Could not verify payment."})

        if verification.get("status") != "COMPLETE":
            logger.warning(f"eSewa: Verification failed for {transaction_uuid}")
            return render(request, "paysetup/failure.html", {"message": "Payment verification failed."})

        # Mark the order as paid
        try:
            payment = Payment.objects.get(transaction_uuid=transaction_uuid)
            payment.status = 'COMPLETED'
            payment.ref_id = esewa_response.get("ref_id", "")
            payment.paid_amount = total_amount
            payment.save()

            order = payment.order
            order.is_paid = True
            order.payment_gateway = 'esewa'
            order.save()
        except Payment.DoesNotExist:
            logger.error(f"eSewa: No payment record for transaction_uuid={transaction_uuid}")
            return render(request, "paysetup/failure.html", {"message": "Order not found."})

        return render(request, "paysetup/success.html", {"order": order, "gateway": "eSewa"})


class EsewaFailureView(View):
    def get(self, request):
        return render(request, "paysetup/failure.html", {"message": "Payment was cancelled or failed."})
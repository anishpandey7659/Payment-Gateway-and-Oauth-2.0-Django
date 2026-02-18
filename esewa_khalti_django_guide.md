# eSewa & Khalti Payment Gateway Integration in Django

A complete, production-ready guide for integrating Nepal's two most popular payment gateways into a Django project.

---

## Table of Contents
1. [Project Setup](#1-project-setup)
2. [Models](#2-models)
3. [eSewa Integration](#3-esewa-integration)
4. [Khalti Integration](#4-khalti-integration)
5. [URLs](#5-urls)
6. [Templates](#6-templates)
7. [Environment Variables & Settings](#7-environment-variables--settings)
8. [Test Credentials](#8-test-credentials)

---

## 1. Project Setup

```bash
pip install django requests python-dotenv
```

Create a Django app:
```bash
python manage.py startapp payments
```

Add to `INSTALLED_APPS` in `settings.py`:
```python
INSTALLED_APPS = [
    ...
    'payments',
]
```

---

## 2. Models

**`payments/models.py`**

```python
import uuid
from django.db import models

class Order(models.Model):
    order_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    product_name = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    is_paid = models.BooleanField(default=False)
    payment_gateway = models.CharField(
        max_length=20,
        choices=[('esewa', 'eSewa'), ('khalti', 'Khalti')],
        blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Order {self.order_id} - {self.product_name} - Rs.{self.amount}"


class Payment(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('COMPLETED', 'Completed'),
        ('FAILED', 'Failed'),
        ('REFUNDED', 'Refunded'),
    ]

    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name='payment')
    pidx = models.CharField(max_length=200, blank=True)         # Khalti transaction ID
    transaction_uuid = models.CharField(max_length=200, blank=True)  # eSewa transaction UUID
    ref_id = models.CharField(max_length=200, blank=True)       # eSewa ref_id after success
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    paid_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Payment for {self.order.order_id} - {self.status}"
```

Run migrations:
```bash
python manage.py makemigrations payments
python manage.py migrate
```

---

## 3. eSewa Integration

eSewa's v2 API (ePay) uses HMAC-SHA256 signing for security.

### How It Works
1. User clicks "Pay with eSewa" → your site generates a signed form and auto-submits to eSewa
2. User logs in to eSewa and confirms payment
3. eSewa redirects back to your `success_url` with a **base64-encoded** response
4. You decode the response and **verify** the transaction with eSewa's status check API

### 3.1 Helper – HMAC Signature

**`payments/esewa_utils.py`**

```python
import hmac
import hashlib
import base64
import uuid
import json
import requests
from django.conf import settings


def generate_esewa_signature(data_str: str) -> str:
    """
    Generate HMAC-SHA256 signature for eSewa.
    data_str format: "total_amount=100,transaction_uuid=uuid123,product_code=EPAYTEST"
    """
    secret_key = settings.ESEWA_SECRET_KEY.encode('utf-8')
    message = data_str.encode('utf-8')
    signature = hmac.new(secret_key, message, hashlib.sha256).digest()
    return base64.b64encode(signature).decode('utf-8')


def generate_transaction_uuid() -> str:
    return str(uuid.uuid4())


def verify_esewa_payment(product_code: str, total_amount: str, transaction_uuid: str) -> dict:
    """
    Verify a completed eSewa transaction via their status API.
    Returns the JSON response from eSewa.
    """
    url = settings.ESEWA_STATUS_CHECK_URL
    params = {
        "product_code": product_code,
        "total_amount": total_amount,
        "transaction_uuid": transaction_uuid,
    }
    response = requests.get(url, params=params)
    response.raise_for_status()
    return response.json()
```

### 3.2 eSewa Views

**`payments/esewa_views.py`**

```python
import base64
import json
import logging

from django.shortcuts import render, get_object_or_404, redirect
from django.conf import settings
from django.views import View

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
        total_amount = str(order.amount)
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
            "success_url": request.build_absolute_uri(f"/payments/esewa/success/"),
            "failure_url": request.build_absolute_uri(f"/payments/esewa/failure/"),
            "signed_field_names": "total_amount,transaction_uuid,product_code",
            "signature": signature,
        }
        return render(request, "payments/esewa_redirect.html", context)


class EsewaSuccessView(View):
    """
    eSewa redirects here after a successful payment.
    The response data is base64-encoded in the 'data' query param.
    """

    def get(self, request):
        encoded_data = request.GET.get("data")
        if not encoded_data:
            return render(request, "payments/failure.html", {"message": "No payment data received."})

        try:
            decoded_bytes = base64.b64decode(encoded_data)
            esewa_response = json.loads(decoded_bytes.decode('utf-8'))
        except Exception as e:
            logger.error(f"eSewa: Failed to decode response - {e}")
            return render(request, "payments/failure.html", {"message": "Invalid payment response."})

        transaction_uuid = esewa_response.get("transaction_uuid")
        total_amount = esewa_response.get("total_amount")
        status = esewa_response.get("status")

        if status != "COMPLETE":
            return render(request, "payments/failure.html", {"message": f"Payment status: {status}"})

        # --- Verify with eSewa server-to-server ---
        try:
            verification = verify_esewa_payment(
                product_code=settings.ESEWA_PRODUCT_CODE,
                total_amount=total_amount,
                transaction_uuid=transaction_uuid,
            )
        except Exception as e:
            logger.error(f"eSewa: Verification request failed - {e}")
            return render(request, "payments/failure.html", {"message": "Could not verify payment."})

        if verification.get("status") != "COMPLETE":
            logger.warning(f"eSewa: Verification failed for {transaction_uuid}")
            return render(request, "payments/failure.html", {"message": "Payment verification failed."})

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
            return render(request, "payments/failure.html", {"message": "Order not found."})

        return render(request, "payments/success.html", {"order": order, "gateway": "eSewa"})


class EsewaFailureView(View):
    def get(self, request):
        return render(request, "payments/failure.html", {"message": "Payment was cancelled or failed."})
```

---

## 4. Khalti Integration

Khalti's newer e-Payment API (KPG2) uses a server-side initiation flow. You call Khalti's API from your backend, receive a `payment_url`, and redirect the user there.

### How It Works
1. User clicks "Pay with Khalti" → **your server** calls Khalti's `/epayment/initiate/` API
2. Khalti returns a `payment_url` → you redirect the user there
3. User pays → Khalti redirects to your `return_url` with a `pidx` and `txnId`
4. You call Khalti's `/epayment/lookup/` API to **verify** the payment

### 4.1 Khalti Views

**`payments/khalti_views.py`**

```python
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

        return_url = request.build_absolute_uri("/payments/khalti/callback/")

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
            return render(request, "payments/failure.html", {"message": "Could not connect to Khalti."})

        pidx = data.get("pidx")
        payment_url = data.get("payment_url")

        if not pidx or not payment_url:
            logger.error(f"Khalti: Unexpected response - {data}")
            return render(request, "payments/failure.html", {"message": "Invalid Khalti response."})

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
            return render(request, "payments/failure.html", {"message": "Missing payment ID."})

        if status != "Completed":
            # User cancelled or payment failed
            try:
                payment = Payment.objects.get(pidx=pidx)
                payment.status = 'FAILED'
                payment.save()
            except Payment.DoesNotExist:
                pass
            return render(request, "payments/failure.html", {"message": f"Payment status: {status}"})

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
            return render(request, "payments/failure.html", {"message": "Could not verify payment."})

        if lookup.get("status") != "Completed":
            logger.warning(f"Khalti: Lookup verification failed for pidx={pidx} - {lookup}")
            return render(request, "payments/failure.html", {"message": "Payment verification failed."})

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
            return render(request, "payments/failure.html", {"message": "Order not found."})

        return render(request, "payments/success.html", {"order": order, "gateway": "Khalti"})
```

---

## 5. URLs

**`payments/urls.py`**

```python
from django.urls import path
from .esewa_views import EsewaInitiateView, EsewaSuccessView, EsewaFailureView
from .khalti_views import KhaltiInitiateView, KhaltiCallbackView

urlpatterns = [
    # eSewa
    path("esewa/pay/<uuid:order_id>/", EsewaInitiateView.as_view(), name="esewa_initiate"),
    path("esewa/success/",            EsewaSuccessView.as_view(),   name="esewa_success"),
    path("esewa/failure/",            EsewaFailureView.as_view(),   name="esewa_failure"),

    # Khalti
    path("khalti/pay/<uuid:order_id>/", KhaltiInitiateView.as_view(), name="khalti_initiate"),
    path("khalti/callback/",            KhaltiCallbackView.as_view(), name="khalti_callback"),
]
```

**`myproject/urls.py`** (main urls.py):

```python
from django.urls import path, include

urlpatterns = [
    ...
    path("payments/", include("payments.urls")),
]
```

---

## 6. Templates

### `payments/esewa_redirect.html`
This template auto-submits the form to eSewa on page load. The user just sees a brief "Redirecting…" message.

```html
<!DOCTYPE html>
<html>
<head><title>Redirecting to eSewa...</title></head>
<body>
  <p>Please wait, redirecting to eSewa...</p>

  <form id="esewaForm" action="{{ esewa_url }}" method="POST">
    <input type="hidden" name="amount"                  value="{{ amount }}">
    <input type="hidden" name="tax_amount"              value="{{ tax_amount }}">
    <input type="hidden" name="total_amount"            value="{{ total_amount }}">
    <input type="hidden" name="transaction_uuid"        value="{{ transaction_uuid }}">
    <input type="hidden" name="product_code"            value="{{ product_code }}">
    <input type="hidden" name="product_service_charge"  value="{{ product_service_charge }}">
    <input type="hidden" name="product_delivery_charge" value="{{ product_delivery_charge }}">
    <input type="hidden" name="success_url"             value="{{ success_url }}">
    <input type="hidden" name="failure_url"             value="{{ failure_url }}">
    <input type="hidden" name="signed_field_names"      value="{{ signed_field_names }}">
    <input type="hidden" name="signature"               value="{{ signature }}">
  </form>

  <script>
    document.getElementById("esewaForm").submit();
  </script>
</body>
</html>
```

### `payments/success.html`

```html
<!DOCTYPE html>
<html>
<head><title>Payment Successful</title></head>
<body>
  <h1>✅ Payment Successful!</h1>
  <p>Thank you! Your payment via <strong>{{ gateway }}</strong> was successful.</p>
  <p>Order: <strong>{{ order.product_name }}</strong></p>
  <p>Amount: <strong>Rs. {{ order.amount }}</strong></p>
  <a href="/">Go to Home</a>
</body>
</html>
```

### `payments/failure.html`

```html
<!DOCTYPE html>
<html>
<head><title>Payment Failed</title></head>
<body>
  <h1>❌ Payment Failed</h1>
  <p>{{ message }}</p>
  <a href="/">Try Again</a>
</body>
</html>
```

### Checkout Page (example)

```html
<!-- In your order detail template -->
<h2>{{ order.product_name }} - Rs. {{ order.amount }}</h2>

<a href="{% url 'esewa_initiate' order.order_id %}">
  <button>Pay with eSewa</button>
</a>

<a href="{% url 'khalti_initiate' order.order_id %}">
  <button>Pay with Khalti</button>
</a>
```

---

## 7. Environment Variables & Settings

### `.env` file

```env
# eSewa
ESEWA_PRODUCT_CODE=EPAYTEST
ESEWA_SECRET_KEY=8gBm/:&EnhH.1/q
ESEWA_PAYMENT_URL=https://rc-epay.esewa.com.np/api/epay/main/v2/form
ESEWA_STATUS_CHECK_URL=https://uat.esewa.com.np/api/epay/transaction/status/

# Khalti
KHALTI_SECRET_KEY=test_secret_key_dc74e0fd57cb46cd93832aee0a390234
KHALTI_INITIATE_URL=https://a.khalti.com/api/v2/epayment/initiate/
KHALTI_LOOKUP_URL=https://a.khalti.com/api/v2/epayment/lookup/
```

### `settings.py`

```python
import os
from dotenv import load_dotenv
load_dotenv()

# eSewa
ESEWA_PRODUCT_CODE     = os.getenv("ESEWA_PRODUCT_CODE", "EPAYTEST")
ESEWA_SECRET_KEY       = os.getenv("ESEWA_SECRET_KEY", "8gBm/:&EnhH.1/q")
ESEWA_PAYMENT_URL      = os.getenv("ESEWA_PAYMENT_URL", "https://rc-epay.esewa.com.np/api/epay/main/v2/form")
ESEWA_STATUS_CHECK_URL = os.getenv("ESEWA_STATUS_CHECK_URL", "https://uat.esewa.com.np/api/epay/transaction/status/")

# Khalti
KHALTI_SECRET_KEY   = os.getenv("KHALTI_SECRET_KEY", "test_secret_key_dc74e0fd57cb46cd93832aee0a390234")
KHALTI_INITIATE_URL = os.getenv("KHALTI_INITIATE_URL", "https://a.khalti.com/api/v2/epayment/initiate/")
KHALTI_LOOKUP_URL   = os.getenv("KHALTI_LOOKUP_URL", "https://a.khalti.com/api/v2/epayment/lookup/")
```

> **Production URLs:**
> - eSewa: `https://epay.esewa.com.np/api/epay/main/v2/form` (payment) and `https://esewa.com.np/api/epay/transaction/status/` (status)
> - Khalti: `https://khalti.com/api/v2/epayment/initiate/` and `https://khalti.com/api/v2/epayment/lookup/`

---

## 8. Test Credentials

### eSewa (Sandbox)
| Field | Value |
|---|---|
| eSewa ID | 9806800001 / 9806800002 / 9806800003 |
| Password | Nepal@123 |
| MPIN | 1122 |
| OTP Token | 123456 |
| Merchant Code | `EPAYTEST` |
| Secret Key | `8gBm/:&EnhH.1/q` |

### Khalti (Sandbox)
Get your test secret key from the [Khalti Merchant Dashboard](https://test-pay.khalti.com/).

Test phone: `9800000000`, `9800000001`, `9800000002`, `9800000003`, `9800000004`, `9800000005`  
MPIN: `1111`  
OTP: `987654`

---

## Quick Checklist

- [ ] `pip install requests python-dotenv` done
- [ ] `.env` file created with sandbox keys
- [ ] Models migrated
- [ ] `payments/` app added to `INSTALLED_APPS`
- [ ] `path("payments/", include("payments.urls"))` added to root `urls.py`
- [ ] Templates created in `templates/payments/`
- [ ] Test a full flow with sandbox credentials before going live
- [ ] Switch `.env` URLs and keys to production before deploying

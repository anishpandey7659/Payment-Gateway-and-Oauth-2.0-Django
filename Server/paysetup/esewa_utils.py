import hmac
import hashlib
import base64
import uuid
import json
import requests
from django.conf import settings


def generate_esewa_signature(data_str: str) -> str:
    secret_key = settings.ESEWA_SECRET_KEY.encode('utf-8')
    message = data_str.encode('utf-8')
    
    # 👇 Debug
    print(f"SECRET KEY : '{settings.ESEWA_SECRET_KEY}'")
    print(f"MESSAGE    : '{data_str}'")
    
    signature = hmac.new(secret_key, message, hashlib.sha256).digest()
    result = base64.b64encode(signature).decode('utf-8')
    
    print(f"SIGNATURE  : '{result}'")
    
    return result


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
    
    # 👇 Debug
    print(f"Verification URL : {url}")
    print(f"Params           : {params}")
    
    response = requests.get(url, params=params)
    
    print(f"Status Code      : {response.status_code}")
    print(f"Response         : {response.text}")
    
    response.raise_for_status()
    return response.json()
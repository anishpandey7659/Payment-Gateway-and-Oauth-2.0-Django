from django.urls import path
from .esewa_views import EsewaInitiateView, EsewaSuccessView, EsewaFailureView
from .khalti_views import KhaltiInitiateView, KhaltiCallbackView

urlpatterns = [
    # eSewa
     path("esewa/pay/<int:order_id>/", EsewaInitiateView.as_view(), name="esewa_initiate"),
    path("esewa/success/",            EsewaSuccessView.as_view(),   name="esewa_success"),
    path("esewa/failure/",            EsewaFailureView.as_view(),   name="esewa_failure"),

    # Khalti
    path("khalti/pay/<int:order_id>/", KhaltiInitiateView.as_view(), name="khalti_initiate"),
    path("khalti/callback/",            KhaltiCallbackView.as_view(), name="khalti_callback"),
]
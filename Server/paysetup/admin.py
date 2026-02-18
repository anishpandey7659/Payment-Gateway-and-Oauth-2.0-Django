from django.contrib import admin
from .models import Order, Payment
# Register your models here.

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin): 
    list_display = ("order_id", "amount", "created_at")
    search_fields = ("order_id",)

@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("order", "transaction_uuid", "status", "created_at")
    search_fields = ("order__order_id", "transaction_uuid")
    
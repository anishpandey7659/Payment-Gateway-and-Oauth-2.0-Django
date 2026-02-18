from django.db import models

# Create your models here.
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
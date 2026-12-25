from django.db import models


class Charge(models.Model):
    """The gateway's own record. It knows nothing about bookings or seats."""

    ref = models.CharField(max_length=40, unique=True)
    amount_bdt = models.PositiveBigIntegerField()
    return_url = models.CharField(max_length=200, default="")

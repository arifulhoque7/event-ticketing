from django.conf import settings
from django.db import models
from django.db.models import Q


class Event(models.Model):
    organizer = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="events")
    name = models.CharField(max_length=200)
    starts_at = models.DateTimeField()
    timezone = models.CharField(max_length=64)

    hold_minutes = models.PositiveSmallIntegerField()
    max_seats_per_booking = models.PositiveSmallIntegerField()
    # Decision D2: one seat of a free pair may be sold when its section has no other seat for one person.
    allow_pair_split = models.BooleanField(default=True)

    service_fee_bps = models.PositiveIntegerField()  # 1% = 100 basis points
    service_fee_min_poisha = models.PositiveBigIntegerField()
    service_fee_max_poisha = models.PositiveBigIntegerField()
    vat_bps = models.PositiveIntegerField()

    # Goes up by one with every seat change, so a browser can tell that it missed one.
    seat_version = models.PositiveBigIntegerField(default=0)


class Section(models.Model):
    event = models.ForeignKey(Event, models.CASCADE, related_name="sections")
    name = models.CharField(max_length=60)
    price_poisha = models.PositiveBigIntegerField()
    position = models.PositiveSmallIntegerField()
    seat_count = models.PositiveIntegerField(default=0)  # set once by load_venue, so reports need not count

    class Meta:
        ordering = ["position"]
        constraints = [models.UniqueConstraint(fields=["event", "name"], name="section_name_unique")]


class Row(models.Model):
    """The unit we lock. The lonely-seat rule looks at a whole row, so a hold locks whole rows."""

    event = models.ForeignKey(Event, models.CASCADE, related_name="rows")
    section = models.ForeignKey(Section, models.CASCADE, related_name="rows")
    label = models.CharField(max_length=10)
    position = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["event", "label"], name="row_label_unique"),
            models.UniqueConstraint(fields=["event", "position"], name="row_position_unique"),
        ]


class Seat(models.Model):
    event = models.ForeignKey(Event, models.CASCADE, related_name="seats")
    row = models.ForeignKey(Row, models.CASCADE, related_name="seats")
    number = models.PositiveSmallIntegerField()
    label = models.CharField(max_length=20)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["row", "number"], name="seat_number_unique"),
            models.UniqueConstraint(fields=["event", "label"], name="seat_label_unique"),
        ]


class Promotion(models.Model):
    class Kind(models.TextChoices):
        SEAT = "seat"  # taken off each seat of the listed sections
        BOOKING = "booking"  # taken off the subtotal; only the best one applies

    event = models.ForeignKey(Event, models.CASCADE, related_name="promotions")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=60)
    kind = models.CharField(max_length=10, choices=Kind)
    rate_bps = models.PositiveIntegerField()
    priority = models.PositiveSmallIntegerField()  # lowest wins a tie
    sections = models.ManyToManyField(Section, blank=True)
    coupon_code = models.CharField(max_length=40, blank=True)
    min_seats = models.PositiveSmallIntegerField(default=0)
    min_subtotal_poisha = models.PositiveBigIntegerField(default=0)
    cap_poisha = models.PositiveBigIntegerField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["priority"]
        constraints = [
            models.UniqueConstraint(fields=["event", "code"], name="promotion_code_unique"),
            models.CheckConstraint(condition=Q(rate_bps__lte=10_000), name="promotion_rate_max_100"),
        ]


class RefundTier(models.Model):
    event = models.ForeignKey(Event, models.CASCADE, related_name="refund_tiers")
    min_hours_before = models.PositiveIntegerField()
    rate_bps = models.PositiveIntegerField()

    class Meta:
        ordering = ["-min_hours_before"]
        constraints = [
            models.UniqueConstraint(fields=["event", "min_hours_before"], name="refund_tier_unique"),
            models.CheckConstraint(condition=Q(rate_bps__lte=10_000), name="refund_rate_max_100"),
        ]

from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_http_methods

from gateway.models import Charge
from gateway.services import press_button

BUTTONS = {
    "succeed": "Succeed",
    "fail": "Fail",
    "twice": "Succeed, send the webhook twice",
    "late": "Succeed, send the webhook late",
}


@require_http_methods(["GET", "POST"])
def pay_page(request, ref: str):
    charge = get_object_or_404(Charge, ref=ref)
    pressed = request.POST.get("button")
    if pressed in BUTTONS:
        press_button(charge, pressed)
    return render(request, "gateway/pay.html", {"charge": charge, "buttons": BUTTONS, "pressed": BUTTONS.get(pressed)})

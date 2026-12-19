from django import forms
from django.utils import timezone

from .models import Refrigerator


class ThresholdPolicyReplaceForm(forms.Form):
    refrigerator = forms.ModelChoiceField(
        queryset=Refrigerator.objects.order_by("name"),
        required=False,
        label="Refrigerator (blank = global policy)",
    )
    min_temperature = forms.DecimalField(
        max_digits=6, decimal_places=2, label="Minimum temperature (°C)"
    )
    max_temperature = forms.DecimalField(
        max_digits=6, decimal_places=2, label="Maximum temperature (°C)"
    )
    effective_from = forms.DateTimeField(
        initial=timezone.now,
        label="Effective from",
        help_text="The previous policy for the same scope is closed automatically.",
    )

    def clean(self):
        cleaned = super().clean()
        minimum = cleaned.get("min_temperature")
        maximum = cleaned.get("max_temperature")
        if minimum is not None and maximum is not None and minimum >= maximum:
            self.add_error("max_temperature", "Must be greater than the minimum temperature.")
        return cleaned


class TestMeasurementForm(forms.Form):
    refrigerator = forms.ModelChoiceField(
        queryset=Refrigerator.objects.filter(is_active=True)
    )
    temperature = forms.DecimalField(max_digits=6, decimal_places=2, min_value=-100, max_value=100)
    humidity = forms.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["refrigerator"].label = "Active refrigerator"
        self.fields["temperature"].help_text = "Evaluated against this refrigerator’s effective threshold."

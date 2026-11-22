from django import forms

from .models import Sensor


class TestMeasurementForm(forms.Form):
    sensor = forms.ModelChoiceField(
        queryset=Sensor.objects.filter(is_active=True, refrigerator__is_active=True).select_related("refrigerator")
    )
    temperature = forms.DecimalField(max_digits=6, decimal_places=2, min_value=-100, max_value=100)
    humidity = forms.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["sensor"].label = "Active sensor"
        self.fields["temperature"].help_text = "Evaluated against this refrigerator’s effective threshold."

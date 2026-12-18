from django import forms

from .models import Refrigerator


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

from django.contrib import admin

from .models import Dht11, Incident


@admin.register(Dht11)
class Dht11Admin(admin.ModelAdmin):
    list_display = ("id", "dt", "temp", "hum")
    list_filter = ("dt",)
    ordering = ("-dt",)


@admin.register(Incident)
class IncidentAdmin(admin.ModelAdmin):
    list_display = ("id", "is_open", "start_at", "end_at", "counter", "max_temp")
    list_filter = ("is_open", "start_at", "end_at")
    search_fields = ("op1_comment", "op2_comment", "op3_comment")
    ordering = ("-start_at",)

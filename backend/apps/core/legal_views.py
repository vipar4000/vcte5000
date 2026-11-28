"""Páginas legales de la web pública (LSSI-CE y RGPD)."""
from django.conf import settings
from django.shortcuts import render
from django.utils import timezone


def _contexto():
    return {
        'empresa': settings.EMPRESA,
        'anio': timezone.localdate().year,
    }


def aviso_legal(request):
    return render(request, 'legal/aviso_legal.html', _contexto())


def privacidad(request):
    return render(request, 'legal/privacidad.html', _contexto())


def cookies(request):
    return render(request, 'legal/cookies.html', _contexto())

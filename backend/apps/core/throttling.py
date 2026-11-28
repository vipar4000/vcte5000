"""Límite de peticiones para las vistas públicas (sin DRF).

Las vistas de `apps/api` son funciones Django normales, así que el throttling
de DRF no les afecta. Este decorador cuenta las peticiones por IP en la caché
y devuelve 429 cuando se supera el límite.

No requiere Redis: usa la caché configurada (locmem en staging; Redis si se
define REDIS_URL).
"""
import time

from django.core.cache import cache
from django.http import JsonResponse


def _ip_cliente(request):
    """IP real del cliente detrás del proxy de Render."""
    reenviada = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if reenviada:
        return reenviada.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', 'desconocida')


def limitar_peticiones(limite=120, ventana=60, mensaje=None):
    """Limita a `limite` peticiones por IP cada `ventana` segundos.

    Uso:
        @limitar_peticiones(limite=120, ventana=60)
        def api_vehiculos_public(request):
            ...
    """
    def decorador(vista):
        def envoltorio(request, *args, **kwargs):
            ip = _ip_cliente(request)
            minuto = int(time.time() // ventana)
            clave = f'throttle:api:{vista.__name__}:{ip}:{minuto}'
            try:
                peticiones = cache.get_or_set(clave, 0, timeout=ventana + 5)
                peticiones = cache.incr(clave)
            except (ValueError, TypeError):
                # Si la caché no soporta incr, se deja pasar sin contar
                return vista(request, *args, **kwargs)

            if peticiones > limite:
                return JsonResponse(
                    {
                        'error': mensaje or 'Demasiadas peticiones',
                        'detalle': (
                            f'Máximo {limite} peticiones cada {ventana} '
                            f'segundos. Inténtelo más tarde.'
                        ),
                    },
                    status=429,
                    headers={'Retry-After': str(ventana)},
                )
            return vista(request, *args, **kwargs)

        envoltorio.__name__ = vista.__name__
        envoltorio.__doc__ = vista.__doc__
        return envoltorio
    return decorador

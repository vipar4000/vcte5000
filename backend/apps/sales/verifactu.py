"""Código QR de VeriFactu (modalidad NO VERI*FACTU).

El Reglamento (RD 1007/2023) y la Orden HAC/1177/2024 exigen que **todas** las
facturas lleven un código QR con la URL de cotejo de la AEAT, aunque el sistema
no remita registros (modalidad NO VERI*FACTU). La URL lleva cuatro parámetros:

    nif      NIF del obligado a expedir la factura
    numserie número de serie y número de la factura
    fecha    fecha de expedición (DD-MM-AAAA)
    importe  importe total (dos decimales, con el signo si es rectificativa)

Especificación: «Detalle de las especificaciones técnicas del código QR de la
factura» (AEAT, sede electrónica).
"""
import base64
import io
from urllib.parse import urlencode

from django.conf import settings

URL_VALIDAR_QR = 'https://www2.agenciatributaria.gob.es/wlpl/TIKE-CONT/ValidarQR'

# Leyenda obligatoria cuando el sistema NO es VERI*FACTU
LEYENDA_NO_VERIFACTU = (
    'Esta factura ha sido expedida por un sistema informático de facturación '
    'que emite facturas NO VERIFICABLES (es decir, no incluidas en el sistema '
    'VeriFactu).'
)
LEYENDA_QR = 'Factura verificable en la sede electrónica de la AEAT'


def _nif_empresa():
    return (settings.EMPRESA or {}).get('nif', '')


def _fecha_aeat(fecha):
    """La AEAT espera DD-MM-AAAA."""
    return fecha.strftime('%d-%m-%Y')


def _importe_aeat(importe):
    """Dos decimales con punto y sin separador de miles (puede ser negativo)."""
    return f'{importe:.2f}'


def url_cotejo(nif, numserie, fecha, importe):
    """URL del servicio de cotejo de la AEAT para el QR."""
    parametros = urlencode({
        'nif': nif,
        'numserie': numserie,
        'fecha': _fecha_aeat(fecha),
        'importe': _importe_aeat(importe),
    })
    return f'{URL_VALIDAR_QR}?{parametros}'


def qr_png(url, box_size=8, border=2):
    """Devuelve los bytes PNG del QR (corrección de errores M, como la AEAT)."""
    import qrcode

    imagen = qrcode.make(
        url,
        box_size=box_size,
        border=border,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
    )
    buffer = io.BytesIO()
    imagen.save(buffer, format='PNG')
    return buffer.getvalue()


def qr_data_uri(url):
    """QR en formato `data:` para incrustarlo en el HTML del PDF."""
    return 'data:image/png;base64,' + base64.b64encode(qr_png(url)).decode()


def contexto_qr_factura(factura):
    """Datos para pintar el QR de una FacturaVenta (FACT-, R1, R4)."""
    fecha = (
        getattr(factura, 'fecha_emision', None)
        or factura.fecha_operacion
    )
    if hasattr(fecha, 'date'):
        fecha = fecha.date()
    url = url_cotejo(
        nif=_nif_empresa(),
        numserie=factura.codigo_factura,
        fecha=fecha,
        importe=factura.precio_venta_total,
    )
    return {
        'qr_url': url,
        'qr_imagen': qr_data_uri(url),
        'qr_leyenda': LEYENDA_QR,
        'qr_leyenda_no_verifactu': LEYENDA_NO_VERIFACTU,
        'qr_hash': factura.hash_verifactu,
    }


def contexto_qr_reserva(factura):
    """Datos para pintar el QR de una factura de anticipo (A-)."""
    url = url_cotejo(
        nif=_nif_empresa(),
        numserie=factura.codigo,
        fecha=factura.fecha_operacion,
        importe=factura.importe,
    )
    return {
        'qr_url': url,
        'qr_imagen': qr_data_uri(url),
        'qr_leyenda': LEYENDA_QR,
        'qr_leyenda_no_verifactu': LEYENDA_NO_VERIFACTU,
    }

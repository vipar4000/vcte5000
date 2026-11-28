"""Resúmenes de retenciones de nómina para los modelos 111 y 190.

El Modelo 111 es el resumen trimestral de retenciones e ingresos a cuenta del
IRPF sobre rendimientos del trabajo; el 190 es el resumen anual. Ambos se
alimentan de las nóminas registradas (`NominaEstructura`) y de la cuenta 4751,
que es donde quedan las retenciones practicadas.

El resultado es una hoja de trabajo para la gestoría: incluye el detalle por
perceptor, los totales y un aviso con los empleados a los que les falta el NIF.
"""
from decimal import Decimal

from .reports import calcular_trimestre

TRIMESTRES = (1, 2, 3, 4)
CLAVE_190 = 'A'  # rendimientos del trabajo: empleados por cuenta ajena


def _nombre(empleado):
    return empleado.get_full_name().strip() or empleado.username


def _nif(empleado):
    return (getattr(empleado, 'nif', '') or '').strip().upper()


def calcular_modelo_111(anio, trimestre):
    """Resumen trimestral de retenciones del trabajo (Modelo 111)."""
    from apps.payroll.models import NominaEstructura

    if trimestre not in TRIMESTRES:
        raise ValueError('El trimestre debe estar entre 1 y 4.')

    desde, hasta = calcular_trimestre(trimestre, anio)
    nominas = NominaEstructura.objects.filter(
        fecha_nomina__gte=desde, fecha_nomina__lte=hasta,
    ).select_related('empleado')

    perceptores = {}
    for nomina in nominas:
        clave = nomina.empleado_id
        fila = perceptores.setdefault(clave, {
            'nif': _nif(nomina.empleado),
            'nombre': _nombre(nomina.empleado),
            'base': Decimal('0'),
            'retencion': Decimal('0'),
            'nominas': 0,
        })
        fila['base'] += nomina.salario_bruto
        fila['retencion'] += nomina.retencion_irpf
        fila['nominas'] += 1

    filas = sorted(perceptores.values(), key=lambda f: f['nombre'])

    total_base = sum((f['base'] for f in filas), Decimal('0'))
    total_retencion = sum((f['retencion'] for f in filas), Decimal('0'))

    return {
        'anio': anio,
        'trimestre': trimestre,
        'desde': desde,
        'hasta': hasta,
        'filas': filas,
        'num_perceptores': len(filas),
        'total_base': total_base,
        'total_retencion': total_retencion,
        'sin_nif': [f for f in filas if not f['nif']],
    }


def calcular_modelo_190(anio):
    """Resumen anual de retenciones del trabajo (Modelo 190)."""
    from apps.payroll.models import NominaEstructura

    nominas = NominaEstructura.objects.filter(
        fecha_nomina__year=anio,
    ).select_related('empleado')

    perceptores = {}
    for nomina in nominas:
        clave = nomina.empleado_id
        fila = perceptores.setdefault(clave, {
            'nif': _nif(nomina.empleado),
            'nombre': _nombre(nomina.empleado),
            'clave': CLAVE_190,
            'base': Decimal('0'),
            'retencion': Decimal('0'),
            'trimestres': {
                t: {'base': Decimal('0'), 'retencion': Decimal('0')}
                for t in TRIMESTRES
            },
        })
        trimestre = (nomina.fecha_nomina.month - 1) // 3 + 1
        fila['base'] += nomina.salario_bruto
        fila['retencion'] += nomina.retencion_irpf
        fila['trimestres'][trimestre]['base'] += nomina.salario_bruto
        fila['trimestres'][trimestre]['retencion'] += nomina.retencion_irpf

    filas = sorted(perceptores.values(), key=lambda f: f['nombre'])
    for fila in filas:
        fila['trimestres'] = [fila['trimestres'][t] for t in TRIMESTRES]
    total_base = sum((f['base'] for f in filas), Decimal('0'))
    total_retencion = sum((f['retencion'] for f in filas), Decimal('0'))

    return {
        'anio': anio,
        'filas': filas,
        'num_perceptores': len(filas),
        'total_base': total_base,
        'total_retencion': total_retencion,
        'trimestres': TRIMESTRES,
        'sin_nif': [f for f in filas if not f['nif']],
    }

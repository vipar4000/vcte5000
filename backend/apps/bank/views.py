from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponse
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from datetime import date
from decimal import Decimal
from .models import BancoCuenta, BancoMovimiento, Reserva
from .forms import (
    BancoCuentaForm, BancoMovimientoFilterForm,
    ReservaForm, ConciliacionUploadForm, DepositoForm,
)
from .services import (
    crear_movimiento_banco, obtener_cuenta_banco_default,
    conciliar_extracto, marcar_conciliado, conciliacion_batch,
)
from apps.core.formatting import format_euros


# =============================================================================
# CUENTAS BANCARIAS
# =============================================================================

@login_required
def cuenta_list(request):
    """Lista de cuentas bancarias con saldos."""
    cuentas = BancoCuenta.objects.all()

    context = {
        'cuentas': cuentas,
    }
    return render(request, 'bank/cuenta_list.html', context)


@login_required
def cuenta_detail(request, pk):
    """Detalle de cuenta bancaria con movimientos filtrables."""
    cuenta = get_object_or_404(BancoCuenta, pk=pk)
    form = BancoMovimientoFilterForm(request.GET)
    movimientos = cuenta.movimientos.all()

    if form.is_valid():
        if form.cleaned_data.get('fecha_desde'):
            movimientos = movimientos.filter(fecha__gte=form.cleaned_data['fecha_desde'])
        if form.cleaned_data.get('fecha_hasta'):
            movimientos = movimientos.filter(fecha__lte=form.cleaned_data['fecha_hasta'])
        if form.cleaned_data.get('tipo'):
            movimientos = movimientos.filter(tipo=form.cleaned_data['tipo'])
        if form.cleaned_data.get('conciliado') is not None:
            movimientos = movimientos.filter(conciliado=form.cleaned_data['conciliado'])
        if form.cleaned_data.get('busqueda'):
            movimientos = movimientos.filter(
                concepto__icontains=form.cleaned_data['busqueda']
            )

    # Calcular balance
    total_ingresos = movimientos.filter(tipo='INGRESO').aggregate(
        total=Sum('importe'))['total'] or Decimal('0')
    total_egresos = movimientos.filter(tipo='EGRESO').aggregate(
        total=Sum('importe'))['total'] or Decimal('0')

    context = {
        'cuenta': cuenta,
        'movimientos': movimientos[:100],
        'form': form,
        'total_ingresos': total_ingresos,
        'total_egresos': total_egresos,
        'balance': total_ingresos - total_egresos,
    }
    return render(request, 'bank/cuenta_detail.html', context)


@login_required
def cuenta_create(request):
    """Crear cuenta bancaria con deposito inicial opcional."""
    if not request.user.is_admin:
        messages.error(request, 'No tiene permisos para crear cuentas bancarias.')
        return redirect('bank:cuenta_list')

    # Defensa: si el plan contable está vacío (base restaurada o migrada antes
    # de existir la inicialización automática), el desplegable «Cuenta contable»
    # saldría vacío y el formulario no dejaría guardar.
    from apps.accounting.models import CuentaContable, PlanContableDefault
    if not CuentaContable.objects.exists():
        PlanContableDefault.crear_plan_base()

    if request.method == 'POST':
        form = BancoCuentaForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                with transaction.atomic():
                    cuenta = _crear_cuenta_con_deposito(
                        form, request
                    )
            except ValidationError as error:
                messages.error(request, ' '.join(error.messages))
                return render(
                    request, 'bank/cuenta_form.html',
                    {'form': form, 'action': 'crear'},
                )
            return redirect('bank:cuenta_detail', pk=cuenta.pk)
    else:
        form = BancoCuentaForm()

    return render(request, 'bank/cuenta_form.html', {'form': form, 'action': 'crear'})


def _crear_cuenta_con_deposito(form, request):
    """Crea la cuenta y, si hay depósito inicial, su movimiento y asiento.

    Se ejecuta dentro de una transacción (ver `cuenta_create`): si el depósito
    o el asiento fallan, la cuenta **no** se queda creada a medias.
    """
    cuenta = form.save()
    deposito = form.cleaned_data.get('deposito_inicial')
    if deposito and deposito > 0:
        notas = form.cleaned_data.get('notas_deposito', '')
        # La fecha real del abono: si el banco ingreso el dinero dias
        # antes de darse de alta la cuenta, hay que respetarla.
        fecha_deposito = (
            form.cleaned_data.get('fecha_deposito') or date.today()
        )
        asiento = _crear_asiento_deposito(
            cuenta, deposito, 'Deposito inicial', fecha_deposito, request.user
        )
        movimiento = crear_movimiento_banco(
            banco_cuenta=cuenta,
            fecha=fecha_deposito,
            concepto='Deposito inicial',
            tipo='INGRESO',
            importe=deposito,
            asiento=asiento,
            notas=notas,
        )
        soporte = form.cleaned_data.get('soporte_deposito')
        if soporte:
            movimiento.soporte = soporte
            movimiento.save()

        messages.success(
            request, f'Deposito inicial de {deposito} registrado.'
        )

    return cuenta


@login_required
def cuenta_edit(request, pk):
    """Editar cuenta bancaria."""
    if not request.user.is_admin:
        messages.error(request, 'No tiene permisos para editar cuentas bancarias.')
        return redirect('bank:cuenta_list')

    cuenta = get_object_or_404(BancoCuenta, pk=pk)
    if request.method == 'POST':
        form = BancoCuentaForm(request.POST, request.FILES, instance=cuenta, editing=True)
        if form.is_valid():
            cuenta = form.save()
            messages.success(request, f'Cuenta {cuenta.nombre} actualizada.')
            return redirect('bank:cuenta_detail', pk=cuenta.pk)
    else:
        form = BancoCuentaForm(instance=cuenta, editing=True)

    return render(request, 'bank/cuenta_form.html', {'form': form, 'action': 'editar'})


@login_required
def traspaso_create(request, pk):
    """Traspaso de efectivo entre dos cuentas de tesorería (banco <-> caja)."""
    cuenta_origen = get_object_or_404(BancoCuenta, pk=pk)

    if not request.user.is_admin:
        messages.error(request, 'No tiene permisos para registrar traspasos.')
        return redirect('bank:cuenta_detail', pk=cuenta_origen.pk)

    from django.core.exceptions import ValidationError as DjangoValidationError

    from .forms import TraspasoForm
    from .services import crear_traspaso_tesoreria

    if request.method == 'POST':
        form = TraspasoForm(request.POST, request.FILES, origen=cuenta_origen)
        if form.is_valid():
            datos = form.cleaned_data
            try:
                with transaction.atomic():
                    crear_traspaso_tesoreria(
                        origen=datos['origen'],
                        destino=datos['destino'],
                        fecha=datos['fecha'],
                        importe=datos['importe'],
                        concepto=datos['concepto'],
                        soporte=datos.get('soporte'),
                        user=request.user,
                    )
            except (DjangoValidationError, ValueError) as error:
                mensaje = (
                    ' '.join(error.messages)
                    if hasattr(error, 'messages') else str(error)
                )
                messages.error(request, mensaje)
                return render(request, 'bank/traspaso_form.html', {
                    'form': form, 'cuenta_origen': cuenta_origen,
                })
            messages.success(
                request,
                f'Traspaso de {datos["importe"]} EUR registrado: '
                f'{datos["origen"].nombre} → {datos["destino"].nombre}.',
            )
            return redirect('bank:cuenta_detail', pk=datos['origen'].pk)
    else:
        form = TraspasoForm(origen=cuenta_origen)

    return render(request, 'bank/traspaso_form.html', {
        'form': form, 'cuenta_origen': cuenta_origen,
    })


@login_required
def deposito_create(request, cuenta_pk):
    """Agregar un deposito (INGRESO) a una cuenta bancaria existente."""
    cuenta = get_object_or_404(BancoCuenta, pk=cuenta_pk)
    if not request.user.is_admin:
        messages.error(request, 'No tiene permisos para registrar depositos.')
        return redirect('bank:cuenta_detail', pk=cuenta.pk)

    if request.method == 'POST':
        form = DepositoForm(request.POST, request.FILES)
        if form.is_valid():
            importe = form.cleaned_data['importe']
            fecha = form.cleaned_data['fecha']
            concepto = form.cleaned_data['concepto']
            try:
                with transaction.atomic():
                    asiento = _crear_asiento_deposito(
                        cuenta, importe, concepto, fecha, request.user
                    )
                    movimiento = crear_movimiento_banco(
                        banco_cuenta=cuenta,
                        fecha=fecha,
                        concepto=concepto,
                        tipo='INGRESO',
                        importe=importe,
                        asiento=asiento,
                        notas=form.cleaned_data.get('notas', ''),
                    )
                    soporte = request.FILES.get('soporte')
                    if soporte:
                        movimiento.soporte = soporte
                        movimiento.save()
            except ValidationError as error:
                messages.error(request, ' '.join(error.messages))
                return render(request, 'bank/deposito_form.html', {
                    'form': form, 'cuenta': cuenta, 'action': 'crear',
                })
            messages.success(request, f'Deposito de {importe} registrado.')
            return redirect('bank:cuenta_detail', pk=cuenta.pk)
    else:
        form = DepositoForm()

    return render(request, 'bank/deposito_form.html', {
        'form': form, 'cuenta': cuenta, 'action': 'crear'
    })


# =============================================================================
# MOVIMIENTOS BANCARIOS
# =============================================================================

@login_required
def movimiento_list(request):
    """Lista global de movimientos bancarios con filtros."""
    form = BancoMovimientoFilterForm(request.GET)
    movimientos = BancoMovimiento.objects.select_related('banco_cuenta').all()

    if form.is_valid():
        if form.cleaned_data.get('fecha_desde'):
            movimientos = movimientos.filter(fecha__gte=form.cleaned_data['fecha_desde'])
        if form.cleaned_data.get('fecha_hasta'):
            movimientos = movimientos.filter(fecha__lte=form.cleaned_data['fecha_hasta'])
        if form.cleaned_data.get('tipo'):
            movimientos = movimientos.filter(tipo=form.cleaned_data['tipo'])
        if form.cleaned_data.get('conciliado') is not None:
            movimientos = movimientos.filter(conciliado=form.cleaned_data['conciliado'])
        if form.cleaned_data.get('busqueda'):
            movimientos = movimientos.filter(
                concepto__icontains=form.cleaned_data['busqueda']
            )

    context = {
        'movimientos': movimientos[:200],
        'form': form,
    }
    return render(request, 'bank/movimiento_list.html', context)


@login_required
def movimiento_detail(request, pk):
    """Detalle de un movimiento bancario."""
    movimiento = get_object_or_404(
        BancoMovimiento.objects.select_related('banco_cuenta', 'asiento_asociado'),
        pk=pk
    )
    context = {
        'movimiento': movimiento,
    }
    return render(request, 'bank/movimiento_detail.html', context)


# =============================================================================
# CONCILIACIÓN BANCARIA
# =============================================================================

@login_required
def conciliacion_upload(request):
    """Vista para subir extracto bancario y conciliar."""
    if not request.user.is_admin:
        messages.error(request, 'No tiene permisos para conciliación bancaria.')
        return redirect('bank:cuenta_list')

    if request.method == 'POST':
        form = ConciliacionUploadForm(request.POST, request.FILES)
        if form.is_valid():
            archivo = form.cleaned_data['archivo']
            banco_cuenta = form.cleaned_data['banco_cuenta']

            try:
                import csv
                import io
                from datetime import datetime as dt, timedelta

                content = archivo.read().decode('utf-8')

                # Detectar delimitador
                sniffer = csv.Sniffer()
                try:
                    dialect = sniffer.sniff(content[:2048])
                except csv.Error:
                    dialect = csv.excel

                reader = csv.DictReader(io.StringIO(content), dialect=dialect)

                # Mapear columnas comunes del extracto bancario
                col_map = {}
                for col in reader.fieldnames or []:
                    cl = col.strip().lower()
                    if 'fecha' in cl and 'valor' in cl:
                        col_map[col] = 'fecha_valor'
                    elif 'fecha' in cl:
                        col_map[col] = 'fecha'
                    elif 'concepto' in cl or 'descripcion' in cl:
                        col_map[col] = 'concepto'
                    elif 'tipo' in cl or 'operacion' in cl:
                        col_map[col] = 'tipo'
                    elif 'importe' in cl or 'amount' in cl or 'debito' in cl or 'credito' in cl or 'monto' in cl:
                        col_map[col] = 'importe'

                # Leer filas como lista de dicts con columnas normalizadas
                rows = []
                for raw_row in reader:
                    row = {}
                    for orig, mapped in col_map.items():
                        row[mapped] = raw_row.get(orig, '').strip()
                    rows.append(row)

                # Convertir formato de importe (25.000,50 / 2,420.00 / 2420,00 / 2420.00)
                for row in rows:
                    if 'importe' in row:
                        row['importe'] = _parse_importe(str(row['importe']))

                # Convertir fechas
                for row in rows:
                    if 'fecha' in row:
                        row['fecha'] = _parse_fecha(row['fecha'])

                # Normalizar tipo
                for row in rows:
                    if 'tipo' in row:
                        row['tipo'] = _normalizar_tipo(row['tipo'])
                    elif 'importe' in row:
                        row['tipo'] = 'INGRESO' if row['importe'] >= 0 else 'EGRESO'
                    else:
                        raise ValueError('El archivo no contiene columnas "tipo" ni "importe"')

                # Conciliar
                resultados = conciliar_extracto(banco_cuenta, rows)

                # Para filas sin match, buscar candidatos manuales
                from .models import BancoMovimiento
                for r in resultados:
                    if not r['erp_match']:
                        tipo = r['bank_row']['tipo']
                        importe = r['bank_row']['importe']
                        fecha = r['bank_row']['fecha']
                        tolerancia = importe * Decimal('0.10')
                        r['candidatos'] = BancoMovimiento.objects.filter(
                            banco_cuenta=banco_cuenta,
                            tipo=tipo,
                            conciliado=False,
                            importe__gte=importe - tolerancia,
                            importe__lte=importe + tolerancia,
                            fecha__gte=fecha - timedelta(days=30),
                            fecha__lte=fecha + timedelta(days=30),
                        ).order_by('fecha')[:10]
                    else:
                        r['candidatos'] = []

                # Guardar filas del CSV en sesión para conciliación manual
                session_data = []
                for i, r in enumerate(resultados):
                    br = r['bank_row']
                    session_data.append({
                        'idx': i,
                        'fecha': br['fecha'].isoformat() if hasattr(br['fecha'], 'isoformat') else str(br['fecha']),
                        'concepto': br['concepto'],
                        'tipo': br['tipo'],
                        'importe': str(br['importe']),
                    })
                request.session['conciliacion_csv_rows'] = session_data
                request.session['conciliacion_banco_cuenta_id'] = banco_cuenta.pk

                context = {
                    'form': form,
                    'resultados': resultados,
                    'banco_cuenta': banco_cuenta,
                    'procesado': True,
                }
                return render(request, 'bank/conciliacion.html', context)

            except Exception as e:
                messages.error(request, f'Error al procesar el archivo: {str(e)}')
    else:
        form = ConciliacionUploadForm()

    context = {
        'form': form,
        'procesado': False,
    }
    return render(request, 'bank/conciliacion.html', context)


@login_required
def conciliacion_confirmar(request):
    """Confirma la conciliación de movimientos seleccionados."""
    if request.method != 'POST':
        return redirect('bank:conciliacion_upload')

    movimientos_ids = []
    csv_rows_to_create = []

    for key, val in request.POST.items():
        if key.startswith('conciliar_manual_') and val:
            if val.startswith('CSV:'):
                idx = int(val.split(':')[1])
                csv_rows_to_create.append(idx)
            elif val.isdigit():
                movimientos_ids.append(val)

    movimientos_ids.extend(request.POST.getlist('movimientos_conciliar'))

    from datetime import date as date_type
    crear_count = 0

    # Crear BancoMovimiento desde datos del CSV en sesión
    if csv_rows_to_create:
        session_rows = request.session.get('conciliacion_csv_rows', [])
        cuenta_id = request.session.get('conciliacion_banco_cuenta_id')
        if session_rows and cuenta_id:
            for idx in csv_rows_to_create:
                if idx < len(session_rows):
                    row = session_rows[idx]
                    from .models import BancoMovimiento, BancoCuenta
                    _, creado = BancoMovimiento.objects.get_or_create(
                        banco_cuenta_id=cuenta_id,
                        fecha=date_type.fromisoformat(row['fecha']),
                        concepto=row['concepto'],
                        tipo=row['tipo'],
                        importe=Decimal(row['importe']),
                        defaults={
                            'conciliado': True,
                            'notas': 'Conciliado desde extracto CSV (manual)',
                        },
                    )
                    if creado:
                        crear_count += 1
        # Limpiar sesión
        request.session.pop('conciliacion_csv_rows', None)
        request.session.pop('conciliacion_banco_cuenta_id', None)

    if movimientos_ids:
        count = conciliacion_batch(movimientos_ids)
        total = count + crear_count
        msg = f'{total} movimientos conciliados.'
        if crear_count:
            msg += f' {count} del ERP y {crear_count} creados desde el extracto.'
        messages.success(request, msg)
    elif crear_count:
        messages.success(request, f'{crear_count} movimientos creados y conciliados desde extracto.')
    else:
        messages.warning(request, 'No se seleccionaron movimientos para conciliar.')

    return redirect('bank:movimiento_list')


def _normalizar_tipo(valor):
    """Normaliza el tipo de movimiento del extracto bancario."""
    valor = str(valor).upper().strip()
    if any(p in valor for p in ['INGRESO', 'COBRO', 'ABONO', 'CREDITO', 'DEPOSITO']):
        return 'INGRESO'
    elif any(p in valor for p in ['EGRESO', 'CARGO', 'RECIBO', 'TRANSFERENCIA', 'PAGO', 'DEBITO']):
        return 'EGRESO'
    return 'INGRESO' if valor.startswith('+') else 'EGRESO'


def _parse_fecha(valor):
    """Parsea una fecha en varios formatos comunes (dd/mm/aaaa, dd-mm-aaaa, etc.)."""
    from datetime import datetime
    valor = str(valor).strip()
    for fmt in ('%d/%m/%Y', '%d-%m-%Y', '%Y-%m-%d', '%d.%m.%Y', '%d/%m/%y'):
        try:
            return datetime.strptime(valor, fmt).date()
        except ValueError:
            continue
    raise ValueError(f'No se pudo parsear la fecha: "{valor}"')


def _parse_importe(valor):
    """Parsea un importe en formato español o ingles.

    Spanish:  2.420,00 → 2420.00
    English:  2,420.00 → 2420.00
    Simple:   2420.00  → 2420.00
    Simple:   2420,00  → 2420.00
    """
    valor = str(valor).strip()
    if not valor:
        return Decimal('0')

    negativo = False
    if valor.startswith('(') and valor.endswith(')'):
        negativo = True
        valor = valor[1:-1]
    if valor.endswith('-'):
        negativo = True
        valor = valor[:-1]
    valor = valor.replace('€', '').replace('$', '').replace(' ', '')

    tiene_punto = '.' in valor
    tiene_coma = ',' in valor

    if tiene_punto and tiene_coma:
        pos_punto = valor.rindex('.')
        pos_coma = valor.rindex(',')
        if pos_punto > pos_coma:
            # English: 2,420.00
            valor = valor.replace(',', '')
        else:
            # Spanish: 2.420,00
            valor = valor.replace('.', '').replace(',', '.')
    elif tiene_coma:
        parts = valor.split(',')
        if len(parts) == 2 and len(parts[1]) <= 2:
            # 2420,00 → decimal
            valor = valor.replace(',', '.')
        else:
            # 2,420,000 or just 2420,00 with more → thousands
            valor = valor.replace(',', '')
    elif tiene_punto:
        parts = valor.split('.')
        if len(parts) == 2 and len(parts[1]) <= 2:
            # 2420.00 → already decimal
            pass
        else:
            # 2.420.000 → thousands
            valor = valor.replace('.', '')

    result = Decimal(valor) if valor else Decimal('0')
    if negativo:
        result = -result
    return result


# =============================================================================
# RESERVAS
# =============================================================================

@login_required
def reserva_list(request):
    """Lista de reservas."""
    reservas = Reserva.objects.select_related('vehiculo', 'created_by').all()

    estado = request.GET.get('estado', '')
    if estado:
        reservas = reservas.filter(estado=estado)

    context = {
        'reservas': reservas[:50],
        'estado_filtro': estado,
    }
    return render(request, 'bank/reserva_list.html', context)


@login_required
def reserva_create(request):
    """Crear una nueva reserva (arras/señal)."""
    if request.method == 'POST':
        form = ReservaForm(request.POST)
        if form.is_valid():
            reserva = form.save(commit=False)
            reserva.created_by = request.user

            # Un vehículo no puede tener dos señales activas a la vez
            if Reserva.objects.filter(
                vehiculo=reserva.vehiculo, estado='ACTIVA'
            ).exists():
                messages.error(
                    request,
                    f'{reserva.vehiculo} ya tiene una reserva activa. '
                    f'Conviértala en venta o cancélela antes de crear otra.',
                )
                return render(request, 'bank/reserva_form.html', {
                    'form': form, 'action': 'crear',
                })

            # Tesorería: caja (570) si la señal se cobra en efectivo; si no,
            # la cuenta bancaria por defecto.
            if reserva.metodo_pago == 'EFECTIVO':
                from apps.accounting.models import CuentaContable
                from apps.bank.services import cuenta_banco_para_pago

                cuenta_570 = CuentaContable.objects.filter(codigo='570').first()
                banco_cuenta = (
                    cuenta_banco_para_pago(cuenta_570) if cuenta_570 else None
                ) or obtener_cuenta_banco_default()
            else:
                banco_cuenta = obtener_cuenta_banco_default()
            if not banco_cuenta:
                messages.error(request, 'No hay cuentas de tesorería configuradas.')
                return redirect('bank:reserva_list')

            # Crear movimiento bancario de ingreso
            with transaction.atomic():
                movimiento = crear_movimiento_banco(
                    banco_cuenta=banco_cuenta,
                    fecha=reserva.fecha_reserva,
                    concepto=f"Reserva/Señal {reserva.vehiculo} - {reserva.cliente_nombre}",
                    tipo='INGRESO',
                    importe=reserva.importe_reserva,
                    vehiculo=reserva.vehiculo,
                )
                reserva.banco_movimiento = movimiento
                reserva.save()

                # Asiento del anticipo (con IVA). Se postea y se enlaza con el
                # movimiento, igual que hace la venta: así la traza es completa.
                asiento = _crear_asiento_reserva(reserva, request.user, banco_cuenta=banco_cuenta)
                if asiento.esta_cuadrado:
                    asiento.estado = 'POSTEADO'
                    asiento.save(update_fields=['estado'])
                movimiento.asiento_asociado = asiento
                movimiento.save(update_fields=['asiento_asociado'])

            messages.success(
                request,
                f'Reserva creada: {format_euros(reserva.importe_reserva)} - {reserva.vehiculo}'
            )
            return redirect('bank:reserva_detail', pk=reserva.pk)
    else:
        form = ReservaForm()

    context = {
        'form': form,
        'action': 'crear',
    }
    return render(request, 'bank/reserva_form.html', context)


@login_required
def reserva_detail(request, pk):
    """Detalle de una reserva."""
    reserva = get_object_or_404(
        Reserva.objects.select_related('vehiculo', 'banco_movimiento', 'venta'),
        pk=pk
    )

    context = {
        'reserva': reserva,
    }
    return render(request, 'bank/reserva_detail.html', context)


@login_required
def reserva_convertir(request, pk):
    """Convierte una reserva activa en una venta."""
    if request.method != 'POST':
        return redirect('bank:reserva_detail', pk=pk)

    reserva = get_object_or_404(Reserva, pk=pk, estado='ACTIVA')

    if reserva.venta:
        messages.warning(request, 'Esta reserva ya tiene una venta asociada.')
        return redirect('bank:reserva_detail', pk=pk)

    # Redirigir al formulario de venta con datos pre-cargados
    messages.info(
        request,
        f'Reserva de {format_euros(reserva.importe_reserva)} será descontada del precio de venta.'
    )
    return redirect(
        f'/erp/ventas/nueva/?vehiculo={reserva.vehiculo.pk}'
        f'&reserva={reserva.pk}'
    )


@login_required
def reserva_factura(request, pk):
    """Emite (si hace falta) y descarga la factura de entrega a cuenta."""
    from django.http import HttpResponse

    from .models import FacturaReserva
    from .services import generar_pdf_factura_reserva

    reserva = get_object_or_404(
        Reserva.objects.select_related('vehiculo'), pk=pk
    )
    if not (request.user.is_admin or request.user.is_vendedor):
        messages.error(request, 'No tiene permisos para emitir facturas de reserva.')
        return redirect('bank:reserva_detail', pk=pk)

    factura = FacturaReserva.objects.filter(reserva=reserva).first()
    if factura is None:
        vehiculo = reserva.vehiculo
        concepto = (
            f'Entrega a cuenta reserva {vehiculo.marca} {vehiculo.modelo} '
            f'({vehiculo.matricula}) - Bastidor {vehiculo.bastidor}'
        )
        factura = FacturaReserva.objects.create(
            reserva=reserva,
            codigo=FacturaReserva.generar_siguiente_codigo(),
            fecha_operacion=reserva.fecha_reserva,
            importe=reserva.importe_reserva,
            metodo_pago=reserva.metodo_pago,
            concepto=concepto,
            created_by=request.user,
        )

    # Si ya está generada y el archivo sigue ahí, se reutiliza (más rápido)
    pdf_bytes = None
    if factura.pdf:
        from django.core.files.storage import default_storage

        try:
            if default_storage.exists(factura.pdf.name):
                with default_storage.open(factura.pdf.name, 'rb') as archivo:
                    pdf_bytes = archivo.read()
        except OSError:
            pdf_bytes = None

    if pdf_bytes is None:
        pdf_bytes = generar_pdf_factura_reserva(factura)

    respuesta = HttpResponse(pdf_bytes, content_type='application/pdf')
    respuesta['Content-Disposition'] = (
        f'inline; filename="factura_anticipo_{factura.codigo}.pdf"'
    )
    return respuesta


@login_required
def reserva_cancelar(request, pk):
    """Cancela una reserva (devolución o penalización)."""
    if request.method != 'POST':
        return redirect('bank:reserva_detail', pk=pk)

    reserva = get_object_or_404(Reserva, pk=pk, estado='ACTIVA')
    accion = request.POST.get('accion', 'DEVUELTA')

    if accion not in ('DEVUELTA', 'PENALIZADA'):
        messages.error(request, 'Acción no válida.')
        return redirect('bank:reserva_detail', pk=pk)

    from django.core.exceptions import ValidationError

    try:
        with transaction.atomic():
            reserva.estado = accion
            reserva.save(update_fields=['estado'])

            from apps.bank.services import crear_asiento_devolucion_reserva

            if accion == 'DEVUELTA':
                banco_cuenta = reserva.banco_movimiento.banco_cuenta
                movimiento = crear_movimiento_banco(
                    banco_cuenta=banco_cuenta,
                    fecha=timezone.localdate(),
                    concepto=f"Devolución reserva {reserva.vehiculo} - {reserva.cliente_nombre}",
                    tipo='EGRESO',
                    importe=reserva.importe_reserva,
                )
                # Asiento DEBE 438 / HABER tesorería: sin él, la 438 se queda
                # con el anticipo y la tesorería del balance no cuadra.
                crear_asiento_devolucion_reserva(
                    reserva, request.user, movimiento=movimiento,
                )
            else:
                # PENALIZADA: el dinero queda en la empresa -> ingreso (759)
                crear_asiento_devolucion_reserva(reserva, request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect('bank:reserva_detail', pk=pk)

    messages.success(request, f'Reserva {reserva.get_estado_display().lower()} correctamente.')
    return redirect('bank:reserva_detail', pk=pk)


def _crear_asiento_deposito(cuenta, importe, concepto, fecha, user):
    """Crea el asiento contable de un deposito: DEBE 572 (banco) / HABER 110 (resultados no asignados)."""
    from apps.accounting.models import AsientoContable, MovimientoContable, CuentaContable
    from apps.accounting.views import generar_numero_asiento

    cuenta_banco = CuentaContable.objects.get(codigo='572')
    cuenta_resultados = CuentaContable.objects.get(codigo='110')

    asiento = AsientoContable.objects.create(
        numero=generar_numero_asiento(),
        fecha=fecha,
        concepto=f'{concepto} - {cuenta.nombre}',
        estado='POSTEADO',
        tipo_documento='Banco',
        created_by=user,
    )

    MovimientoContable.objects.create(
        asiento=asiento, cuenta=cuenta_banco,
        debe=Decimal(str(importe)), haber=Decimal('0'),
        descripcion=f'{concepto} {cuenta.nombre}',
    )

    MovimientoContable.objects.create(
        asiento=asiento, cuenta=cuenta_resultados,
        debe=Decimal('0'), haber=Decimal(str(importe)),
        descripcion=f'{concepto} {cuenta.nombre}',
    )

    return asiento


def _crear_asiento_reserva(reserva, user, banco_cuenta=None):
    """Crea el asiento contable del anticipo por reserva."""
    from apps.accounting.models import AsientoContable, MovimientoContable, CuentaContable
    from apps.accounting.views import generar_numero_asiento

    if banco_cuenta is not None:
        cuenta_banco = banco_cuenta.cuenta_contable
    else:
        cuenta_banco = CuentaContable.objects.get(codigo='572')
    cuenta_anticipos = CuentaContable.objects.get(codigo='438')

    asiento = AsientoContable.objects.create(
        numero=generar_numero_asiento(),
        fecha=reserva.fecha_reserva,
        concepto=f"Anticipo reserva {reserva.vehiculo} - {reserva.cliente_nombre}",
        estado='BORRADOR',
        tipo_documento='Reserva',
        documento_id=reserva.pk,
        created_by=user,
    )

    MovimientoContable.objects.create(
        asiento=asiento, cuenta=cuenta_banco,
        debe=reserva.importe_reserva, haber=Decimal('0'),
        descripcion=f"Cobro reserva {reserva.cliente_nombre}",
    )

    # Entrega a cuenta REBU: el importe íntegro queda como anticipo (438).
    # El IVA se liquidará sobre el margen en la factura final de la venta.
    MovimientoContable.objects.create(
        asiento=asiento, cuenta=cuenta_anticipos,
        debe=Decimal('0'), haber=reserva.importe_reserva,
        descripcion="Entrega a cuenta (anticipo cliente)",
    )

    return asiento

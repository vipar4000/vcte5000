from datetime import date
from decimal import Decimal

from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model

from apps.accounting.models import (
    CuentaContable, AsientoContable, MovimientoContable, PlanContableDefault,
)
from apps.accounting import reports
from apps.workshop.models import Material


User = get_user_model()


class InicializacionAutomaticaPlanTest(TestCase):
    """El PGC se crea solo al migrar (post_migrate), sin pasar por Contabilidad."""

    def test_la_senal_post_migrate_crea_el_plan(self):
        """Comprueba el cableado real de la señal, no solo la función."""
        from django.apps import apps
        from django.db.models.signals import post_migrate

        CuentaContable.objects.all().delete()
        self.assertEqual(CuentaContable.objects.count(), 0)

        config = apps.get_app_config('accounting')
        post_migrate.send(
            sender=config, app_config=config, verbosity=0,
            interactive=False, using='default',
        )

        self.assertTrue(
            CuentaContable.objects.filter(codigo='572').exists(),
            'La señal post_migrate debe crear el plan contable',
        )

    def test_el_receptor_es_idempotente(self):
        from apps.accounting.apps import inicializar_pgc

        CuentaContable.objects.all().delete()
        inicializar_pgc()
        total = CuentaContable.objects.count()
        self.assertGreaterEqual(total, 56)

        inicializar_pgc()
        self.assertEqual(CuentaContable.objects.count(), total)




class BaseReportesTestCase(TestCase):
    """Seed compartido: plan contable, materiales y asientos posteados."""

    @classmethod
    def setUpTestData(cls):
        PlanContableDefault.crear_plan_base()
        cls.user = User.objects.create_user(
            username='testadmin',
            password='testpass123!',
            rol='ADMIN',
        )

        cls.material_aceite = Material.objects.create(
            nombre='Aceite motor', unidad='litros', stock_actual=50, stock_minimo=20,
            precio_unitario=Decimal('4.00'),
        )
        cls.material_filtro = Material.objects.create(
            nombre='Filtro de aceite', unidad='unidades', stock_actual=10, stock_minimo=5,
            precio_unitario=Decimal('15.00'),
        )
        Material.objects.create(
            nombre='Pastillas de freno', unidad='unidades', stock_actual=0, stock_minimo=2,
            precio_unitario=Decimal('100.00'),
        )

        cls.crear_asiento('1', date(2026, 1, 15), 'Venta coche 2026', [
            ('430', Decimal('12100.00'), Decimal('0')),
            ('700', Decimal('0'), Decimal('10000.00')),
            ('471', Decimal('0'), Decimal('2100.00')),
        ])
        cls.crear_asiento('2', date(2026, 2, 10), 'Compra coche 2026', [
            ('600', Decimal('6000.00'), Decimal('0')),
            ('472', Decimal('1260.00'), Decimal('0')),
            ('400', Decimal('0'), Decimal('7260.00')),
        ])
        cls.crear_asiento('3', date(2026, 3, 5), 'Nomina marzo 2026', [
            ('640', Decimal('2000.00'), Decimal('0')),
            ('570', Decimal('0'), Decimal('2000.00')),
        ])
        cls.crear_asiento('4', date(2026, 3, 20), 'Cierre trimestre 2026', [
            ('621', Decimal('1000.00'), Decimal('0')),
            ('630', Decimal('500.00'), Decimal('0')),
            ('680', Decimal('300.00'), Decimal('0')),
            ('570', Decimal('0'), Decimal('1800.00')),
        ])
        cls.crear_asiento('5', date(2026, 4, 1), 'Borrador no posteado', [
            ('430', Decimal('100.00'), Decimal('0')),
            ('700', Decimal('0'), Decimal('100.00')),
        ], estado='BORRADOR')
        cls.crear_asiento('6', date(2026, 5, 1), 'Entrada inventario 2026', [
            ('310', Decimal('3000.00'), Decimal('0')),
            ('570', Decimal('0'), Decimal('3000.00')),
        ])
        cls.crear_asiento('7', date(2025, 12, 1), 'Venta coche 2025', [
            ('430', Decimal('6050.00'), Decimal('0')),
            ('700', Decimal('0'), Decimal('5000.00')),
            ('471', Decimal('0'), Decimal('1050.00')),
        ])
        cls.crear_asiento('8', date(2026, 6, 1), 'Compra materias primas', [
            ('320', Decimal('500.00'), Decimal('0')),
            ('400', Decimal('0'), Decimal('500.00')),
        ])

    @classmethod
    def crear_asiento(cls, numero, fecha, concepto, lineas, estado='POSTEADO'):
        asiento = AsientoContable.objects.create(
            numero=numero,
            fecha=fecha,
            concepto=concepto,
            estado=estado,
            created_by=cls.user,
        )
        for codigo, debe, haber in lineas:
            MovimientoContable.objects.create(
                asiento=asiento,
                cuenta=CuentaContable.objects.get(codigo=codigo),
                debe=debe,
                haber=haber,
            )
        return asiento


class DiarioTests(BaseReportesTestCase):

    def test_orden_cronologico_y_contaje(self):
        diario = reports.obtener_asientos_diario(date(2026, 1, 1), date(2026, 12, 31))
        self.assertEqual(diario['n_asientos'], 6)
        self.assertEqual([a['numero'] for a in diario['asientos']], ['1', '2', '3', '4', '6', '8'])

    def test_solo_asientos_posteados(self):
        diario = reports.obtener_asientos_diario(date(2026, 1, 1), date(2026, 12, 31))
        numeros = [a['numero'] for a in diario['asientos']]
        self.assertNotIn('5', numeros)

    def test_asientos_cuadrados(self):
        diario = reports.obtener_asientos_diario(date(2026, 1, 1), date(2026, 12, 31))
        for a in diario['asientos']:
            self.assertEqual(a['total_debe'], a['total_haber'])

    def test_totales_generales(self):
        diario = reports.obtener_asientos_diario(date(2026, 1, 1), date(2026, 12, 31))
        self.assertEqual(diario['total_debe'], Decimal('26660.00'))
        self.assertEqual(diario['total_haber'], Decimal('26660.00'))

    def test_filtro_por_fechas(self):
        diario = reports.obtener_asientos_diario(date(2026, 1, 1), date(2026, 2, 28))
        self.assertEqual([a['numero'] for a in diario['asientos']], ['1', '2'])

    def test_excluye_ejercicio_anterior(self):
        diario = reports.obtener_asientos_diario(date(2027, 1, 1), date(2027, 12, 31))
        self.assertEqual(diario['n_asientos'], 0)


class MayorTests(BaseReportesTestCase):

    def test_saldo_corrido(self):
        resultado = reports.obtener_movimientos_cuenta('570', date(2026, 1, 1), date(2026, 12, 31))
        self.assertEqual([m['saldo'] for m in resultado['movimientos']],
                         [Decimal('-2000'), Decimal('-3800'), Decimal('-6800')])
        self.assertEqual(resultado['total_debe'], Decimal('0'))
        self.assertEqual(resultado['total_haber'], Decimal('6800'))
        self.assertEqual(resultado['saldo_final'], Decimal('-6800'))

    def test_filtro_por_fechas(self):
        resultado = reports.obtener_movimientos_cuenta('570', date(2026, 3, 1), date(2026, 3, 31))
        self.assertEqual(len(resultado['movimientos']), 2)
        self.assertEqual(resultado['saldo_final'], Decimal('-3800'))

    def test_cuenta_inexistente(self):
        self.assertIsNone(reports.obtener_movimientos_cuenta('999', date(2026, 1, 1), date(2026, 12, 31)))

    def test_excluye_borradores(self):
        resultado = reports.obtener_movimientos_cuenta('430', date(2026, 1, 1), date(2026, 12, 31))
        self.assertEqual(len(resultado['movimientos']), 1)
        self.assertEqual(resultado['total_debe'], Decimal('12100'))
        self.assertEqual(resultado['saldo_final'], Decimal('12100'))

    def test_cuenta_de_ingresos_saldo_negativo(self):
        resultado = reports.obtener_movimientos_cuenta('700', date(2026, 1, 1), date(2026, 12, 31))
        self.assertEqual(resultado['saldo_final'], Decimal('-10000'))


class ExistenciasTests(BaseReportesTestCase):

    def test_valoracion_materiales(self):
        data = reports.obtener_valor_existencias()
        self.assertEqual(data['total_valor'], Decimal('350'))
        items = {i['nombre']: i for i in data['materiales']}
        self.assertEqual(items['Aceite motor']['valor'], Decimal('200'))
        self.assertEqual(items['Filtro de aceite']['valor'], Decimal('150'))
        self.assertEqual(items['Pastillas de freno']['valor'], Decimal('0'))

    def test_saldo_contable_por_cuentas_300_330(self):
        data = reports.obtener_valor_existencias()
        self.assertEqual(data['saldo_contable'], Decimal('3500'))

    def test_diferencia(self):
        data = reports.obtener_valor_existencias()
        self.assertEqual(data['diferencia'], Decimal('-3150'))

    def test_items_contienen_campos(self):
        data = reports.obtener_valor_existencias()
        for item in data['materiales']:
            self.assertIn('nombre', item)
            self.assertIn('unidad', item)
            self.assertIn('stock', item)
            self.assertIn('precio', item)
            self.assertIn('valor', item)


class BalanceTests(BaseReportesTestCase):

    def test_cuadre_activo_pasivo_patrimonio(self):
        balance = reports.calcular_balance(date(2026, 12, 31))
        self.assertEqual(balance['activo']['total'], balance['total_pasivo_patrimonio'])

    def test_activo(self):
        balance = reports.calcular_balance(date(2026, 12, 31))
        self.assertEqual(balance['activo']['no_corriente']['inmovilizado'], Decimal('0'))
        self.assertEqual(balance['activo']['corriente']['existencias'], Decimal('3500'))
        self.assertEqual(balance['activo']['corriente']['clientes'], Decimal('18150'))
        self.assertEqual(balance['activo']['corriente']['tesoreria'], Decimal('-6800'))
        self.assertEqual(balance['activo']['total'], Decimal('14850'))

    def test_pasivo(self):
        balance = reports.calcular_balance(date(2026, 12, 31))
        self.assertEqual(balance['pasivo']['corriente']['proveedores'], Decimal('7760'))
        self.assertEqual(balance['pasivo']['corriente']['iva_repercutido'], Decimal('3150'))
        self.assertEqual(balance['pasivo']['corriente']['iva_soportado'], Decimal('1260'))
        self.assertEqual(balance['pasivo']['corriente']['total'], Decimal('9650'))

    def test_patrimonio_neto(self):
        balance = reports.calcular_balance(date(2026, 12, 31))
        self.assertEqual(balance['patrimonio_neto']['resultado_ejercicio'], Decimal('5200'))
        self.assertEqual(balance['patrimonio_neto']['total'], Decimal('5200'))

    def test_fecha_de_corte_excluye_anio_siguiente(self):
        balance = reports.calcular_balance(date(2025, 12, 31))
        self.assertEqual(balance['activo']['total'], Decimal('6050'))
        self.assertEqual(balance['activo']['total'], balance['total_pasivo_patrimonio'])


class PyGTests(BaseReportesTestCase):

    def test_cascada_resultados(self):
        pyg = reports.calcular_pyg(date(2026, 1, 1), date(2026, 12, 31))
        self.assertEqual(pyg['ingresos']['ventas'], Decimal('10000'))
        self.assertEqual(pyg['coste_ventas']['compras'], Decimal('6000'))
        self.assertEqual(pyg['resultado_bruto'], Decimal('4000'))
        self.assertEqual(pyg['gastos_operativos']['gastos_personal_total'], Decimal('2000'))
        self.assertEqual(pyg['gastos_operativos']['arrendamientos'], Decimal('1000'))
        self.assertEqual(pyg['ebitda'], Decimal('1000'))
        self.assertEqual(pyg['gastos_financieros'], Decimal('500'))
        self.assertEqual(pyg['resultado_antes_impuestos'], Decimal('500'))
        self.assertEqual(pyg['impuesto_sociedades'], Decimal('300'))
        self.assertEqual(pyg['resultado_neto'], Decimal('200'))

    def test_margenes(self):
        pyg = reports.calcular_pyg(date(2026, 1, 1), date(2026, 12, 31))
        self.assertEqual(float(pyg['margen_bruto_pct']), 40.0)
        self.assertEqual(float(pyg['margen_ebitda_pct']), 10.0)
        self.assertEqual(float(pyg['margen_neto_pct']), 2.0)

    def test_anio_sin_movimientos(self):
        pyg = reports.calcular_pyg(date(2024, 1, 1), date(2024, 12, 31))
        self.assertEqual(pyg['ingresos']['ventas'], Decimal('0'))
        self.assertEqual(pyg['resultado_neto'], Decimal('0'))
        self.assertEqual(pyg['margen_neto_pct'], Decimal('0'))


class IvaTests(BaseReportesTestCase):

    def test_primer_trimestre_2026(self):
        libro = reports.calcular_libro_iva(date(2026, 1, 1), date(2026, 3, 31))
        self.assertEqual(libro['iva_repercutido']['total'], Decimal('2100'))
        self.assertEqual(libro['iva_soportado']['total'], Decimal('1260'))
        self.assertEqual(libro['iva_repercutido']['base_imponible'], Decimal('10000'))
        self.assertEqual(libro['iva_soportado']['base_imponible'], Decimal('6000'))
        self.assertEqual(libro['cuota_liquidar'], Decimal('840'))
        self.assertFalse(libro['a_favor_cliente'])

    def test_cuarto_trimestre_2025(self):
        libro = reports.calcular_libro_iva(date(2025, 10, 1), date(2025, 12, 31))
        self.assertEqual(libro['iva_repercutido']['total'], Decimal('1050'))
        self.assertEqual(libro['iva_soportado']['total'], Decimal('0'))
        self.assertEqual(libro['cuota_liquidar'], Decimal('1050'))

    def test_trimestre_sin_movimientos(self):
        libro = reports.calcular_libro_iva(date(2026, 4, 1), date(2026, 6, 30))
        self.assertEqual(libro['cuota_liquidar'], Decimal('0'))
        self.assertFalse(libro['a_favor_cliente'])


class ComparativaTests(BaseReportesTestCase):

    def test_variacion_ventas(self):
        comparativa = reports.calcular_comparativa(2026, 2025)
        self.assertEqual(float(comparativa['ventas']['variacion']), 100.0)

    def test_variacion_negativa(self):
        comparativa = reports.calcular_comparativa(2026, 2025)
        self.assertEqual(float(comparativa['resultado_bruto']['variacion']), -20.0)
        self.assertEqual(float(comparativa['ebitda']['variacion']), -80.0)
        self.assertEqual(float(comparativa['resultado_neto']['variacion']), -96.0)

    def test_coste_ventas_sin_anterior(self):
        comparativa = reports.calcular_comparativa(2026, 2025)
        self.assertEqual(float(comparativa['coste_ventas']['variacion']), 100.0)

    def test_estructura(self):
        comparativa = reports.calcular_comparativa(2026, 2025)
        self.assertEqual(comparativa['anio_actual'], 2026)
        self.assertEqual(comparativa['anio_anterior'], 2025)


class ReportViewsTests(BaseReportesTestCase):

    def setUp(self):
        self.client.force_login(self.user)

    def test_login_requerido(self):
        anon = Client()
        resp = anon.get('/erp/contabilidad/informes/')
        self.assertEqual(resp.status_code, 302)

    def test_informes_list_9_tarjetas(self):
        resp = self.client.get('/erp/contabilidad/informes/')
        self.assertEqual(resp.status_code, 200)
        for titulo in [
            'Pérdidas y Ganancias',
            'Balance de Situación',
            'Libro IVA / Modelo 303',
            'Comparativa Año a Año',
            'Facturas de Compra',
            'Libro Diario',
            'Libro Mayor',
            'Valoración Existencias',
            'Tareas Programadas',
        ]:
            self.assertContains(resp, titulo)

    def test_pyg_view(self):
        resp = self.client.get('/erp/contabilidad/informes/pyg/', {'anio': 2026})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['pyg']['resultado_neto'], Decimal('200'))

    def test_balance_view_con_desglose(self):
        resp = self.client.get('/erp/contabilidad/informes/balance/', {'fecha': '2026-12-31'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['balance']['activo']['total'], Decimal('14850'))
        cuentas = resp.context['cuentas_balance']
        existencias = list(cuentas['existencias'])
        self.assertEqual([c['cuenta__codigo'] for c in existencias], ['310', '320'])
        self.assertEqual(sum(c['saldo'] for c in existencias), Decimal('3500'))
        clientes = list(cuentas['clientes'])
        self.assertEqual(clientes[0]['cuenta__codigo'], '430')
        self.assertEqual(clientes[0]['saldo'], Decimal('18150'))
        self.assertEqual(list(cuentas['activo_no_corriente']), [])

    def test_iva_view(self):
        resp = self.client.get('/erp/contabilidad/informes/iva/', {'anio': 2026, 'trimestre': 1})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['libro_iva']['cuota_liquidar'], Decimal('840'))

    def test_comparativa_view(self):
        resp = self.client.get('/erp/contabilidad/informes/comparativa/', {'anio_actual': 2026})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(float(resp.context['comparativa']['ventas']['variacion']), 100.0)

    def test_libro_diario_view(self):
        resp = self.client.get(
            '/erp/contabilidad/informes/libro-diario/',
            {'desde': '2026-01-01', 'hasta': '2026-12-31'},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['diario']['n_asientos'], 6)

    def test_libro_mayor_view(self):
        resp = self.client.get(
            '/erp/contabilidad/informes/libro-mayor/',
            {'cuenta': '570', 'desde': '2026-01-01', 'hasta': '2026-12-31'},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['saldo_final'], Decimal('-6800'))
        self.assertContains(resp, 'Caja')

    def test_libro_mayor_cuenta_inexistente(self):
        resp = self.client.get(
            '/erp/contabilidad/informes/libro-mayor/',
            {'cuenta': '999', 'desde': '2026-01-01', 'hasta': '2026-12-31'},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['error'], 'Cuenta 999 no encontrada')

    def test_existencias_view(self):
        resp = self.client.get('/erp/contabilidad/informes/existencias/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['data']['total_valor'], Decimal('350'))

    def test_facturas_compra_view(self):
        resp = self.client.get('/erp/contabilidad/informes/facturas-compras/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['n_facturas'], 0)


class BotonInicializarEliminadoTest(TestCase):
    """La pantalla de Contabilidad ya no ofrece el boton «Inicializar PGC»."""

    def setUp(self):
        self.admin = User.objects.create_superuser(
            username='admin', email='admin@eurocar.local',
            password='admin123!', rol='ADMIN',
        )
        self.client.force_login(self.admin)

    def test_pantallas_de_contabilidad_sin_boton(self):
        for nombre in ('accounting:asientos', 'accounting:cuentas'):
            respuesta = self.client.get(reverse(nombre))
            self.assertEqual(respuesta.status_code, 200, nombre)
            self.assertNotContains(
                respuesta, 'Inicializar',
                msg_prefix=f'{nombre} no debe ofrecer el boton de inicializar',
            )

    def test_el_endpoint_sigue_disponible_para_mantenimiento(self):
        respuesta = self.client.get(reverse('accounting:inicializar_plan'))
        self.assertEqual(respuesta.status_code, 302)


class IvaBasesYGastoConIvaTests(BaseReportesTestCase):
    """Bases imponibles del 303: incluyen servicios (629) y solo con IVA."""

    def setUp(self):
        self.client.force_login(self.user)

    def test_un_gasto_con_iva_entra_en_la_base_y_en_la_cuota(self):
        from datetime import date
        from decimal import Decimal

        from apps.accounting import reports

        self.crear_asiento('90', date(2026, 11, 10), 'Servicio de limpieza', [
            ('629', Decimal('2700.00'), Decimal('0')),
            ('472', Decimal('567.00'), Decimal('0')),
            ('572', Decimal('0'), Decimal('3267.00')),
        ])

        libro_t4 = reports.calcular_libro_iva(date(2026, 10, 1), date(2026, 12, 31))

        self.assertEqual(libro_t4['iva_soportado']['base_imponible'], Decimal('2700.00'))
        self.assertEqual(libro_t4['iva_soportado']['total'], Decimal('567.00'))
        self.assertEqual(libro_t4['cuota_liquidar'], Decimal('-567.00'))
        self.assertTrue(libro_t4['a_favor_cliente'])

        anual = reports.calcular_libro_iva(date(2026, 1, 1), date(2026, 12, 31))
        self.assertEqual(anual['iva_soportado']['base_imponible'], Decimal('8700.00'))
        self.assertEqual(anual['iva_soportado']['total'], Decimal('1827.00'))

    def test_un_gasto_sin_iva_no_infla_la_base(self):
        from datetime import date
        from decimal import Decimal

        from apps.accounting import reports

        self.crear_asiento('91', date(2026, 11, 12), 'Recibo sin IVA', [
            ('629', Decimal('500.00'), Decimal('0')),
            ('572', Decimal('0'), Decimal('500.00')),
        ])

        libro_t4 = reports.calcular_libro_iva(date(2026, 10, 1), date(2026, 12, 31))

        self.assertEqual(libro_t4['iva_soportado']['base_imponible'], Decimal('0'))
        self.assertEqual(libro_t4['iva_soportado']['total'], Decimal('0'))

    def test_la_vista_avisa_cuando_el_trimestre_esta_vacio(self):
        from datetime import date
        from decimal import Decimal

        self.crear_asiento('92', date(2026, 11, 15), 'Servicio con IVA', [
            ('629', Decimal('1000.00'), Decimal('0')),
            ('472', Decimal('210.00'), Decimal('0')),
            ('572', Decimal('0'), Decimal('1210.00')),
        ])

        respuesta = self.client.get(
            reverse('accounting:iva'), {'anio': 2026, 'trimestre': 2}
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.context['trimestre_sin_datos'])
        self.assertIn(4, respuesta.context['trimestres_con_datos'])
        self.assertContains(respuesta, 'no tiene movimientos de IVA')
        self.assertContains(respuesta, 'Resumen del año')

    def test_la_vista_muestra_los_cuatro_trimestres(self):
        respuesta = self.client.get(
            reverse('accounting:iva'), {'anio': 2026, 'trimestre': 1}
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.context['resumen_trimestres']), 4)
        self.assertFalse(respuesta.context['trimestre_sin_datos'])
        t1 = respuesta.context['resumen_trimestres'][0]
        self.assertEqual(t1['numero'], 1)
        self.assertEqual(t1['cuota'], 840)


class ExistenciasCapitalizacionOTTests(TestCase):
    """La valoración de existencias no se descuadra por la mano de obra.

    Regresión de la prueba del 24/11: diferencia de 33,63 € porque una OT con
    coste tenía su asiento de capitalización sin postear (o sin crear).
    """

    def setUp(self):
        from datetime import date
        from decimal import Decimal

        from apps.accounting.models import (
            AsientoContable, CuentaContable, MovimientoContable,
            PlanContableDefault,
        )
        from apps.workshop.models import OrdenTrabajo
        from apps.vehicles.models import Vehiculo

        PlanContableDefault.crear_plan_base()
        self.admin = User.objects.create_superuser(
            username='admin', email='admin@eurocar.local',
            password='admin123!', rol='ADMIN',
        )
        self.operario = User.objects.create_user(
            username='mecanico1', email='mecanico1@eurocar.local',
            password='mecanico123!', rol='OPERARIO',
            salario_base_mensual=Decimal('1500.00'),
            porcentaje_ss_patronal=Decimal('31.50'),
        )
        self.vehiculo = Vehiculo.objects.create(
            matricula='1234ABC', bastidor='WVWZZZ3CZWE123456',
            marca='Volkswagen', modelo='Golf', anio=2020,
            combustible='DIESEL', kilometraje=90000, tipo_dano='ACCIDENTAL',
            etiqueta_ambiental='C', estado='ADQUIRIDO',
            fecha_adquisicion=date(2026, 10, 1),
            precio_subasta=Decimal('1000.00'), tasas_sala=Decimal('0'),
            logistica_grua=Decimal('0'), created_by=self.admin,
        )

        # Asiento de compra del vehículo: 310 por 1.000
        asiento = AsientoContable.objects.create(
            numero='000901', fecha=date(2026, 10, 1),
            concepto='Compra vehículo', estado='POSTEADO',
            created_by=self.admin,
        )
        MovimientoContable.objects.create(
            asiento=asiento, cuenta=CuentaContable.objects.get(codigo='310'),
            debe=Decimal('1000.00'), haber=Decimal('0'),
        )
        MovimientoContable.objects.create(
            asiento=asiento, cuenta=CuentaContable.objects.get(codigo='572'),
            debe=Decimal('0'), haber=Decimal('1000.00'),
        )

        # OT completada con mano de obra, SIN asiento de capitalización
        self.ot = OrdenTrabajo.objects.create(
            vehiculo=self.vehiculo,
            operario=self.operario,
            titulo='Cambio de parachoques',
            descripcion='Reparación',
            estado='COMPLETADA',
            horas_reales=Decimal('1.50'),
            created_by=self.admin,
        )

    def test_la_ot_sin_contabilizar_no_falsea_la_diferencia(self):
        from apps.accounting import reports

        data = reports.obtener_valor_existencias()

        self.assertGreater(self.ot.coste_total, 0)
        self.assertEqual(data['pendiente_capitalizar'], self.ot.coste_total)
        # El vehículo se valora a su coste capitalizado (sin la OT pendiente)
        self.assertEqual(data['valor_vehiculos'], 1000)
        self.assertEqual(data['total_valor'], 1000)
        self.assertEqual(data['diferencia'], 0)

    def test_el_comando_posteala_y_desaparece_la_diferencia(self):
        from django.core.management import call_command

        from apps.accounting import reports
        from apps.accounting.models import AsientoContable

        call_command('reparar_capitalizacion_ot', verbosity=0)

        asiento = AsientoContable.objects.get(
            tipo_documento='OrdenTrabajo', documento_id=self.ot.pk
        )
        self.assertEqual(asiento.estado, 'POSTEADO')
        self.assertTrue(asiento.esta_cuadrado)

        data = reports.obtener_valor_existencias()
        self.assertEqual(data['pendiente_capitalizar'], 0)
        self.assertEqual(data['valor_vehiculos'], 1000 + self.ot.coste_total)
        self.assertEqual(data['diferencia'], 0)

    def test_el_dry_run_no_toca_nada(self):
        from django.core.management import call_command

        from apps.accounting.models import AsientoContable

        call_command('reparar_capitalizacion_ot', '--dry-run', verbosity=0)

        self.assertFalse(AsientoContable.objects.filter(
            tipo_documento='OrdenTrabajo'
        ).exists())


class AsientoConBancoNoSeAnulaTests(TestCase):
    """H1: anular un asiento con movimiento de banco dejaría el banco descuadrado."""

    def setUp(self):
        from decimal import Decimal

        from apps.accounting.models import (
            AsientoContable, CuentaContable, MovimientoContable,
            PlanContableDefault,
        )
        from apps.bank.models import BancoCuenta, BancoMovimiento

        PlanContableDefault.crear_plan_base()
        self.admin = User.objects.create_superuser(
            username='admin', email='admin@eurocar.local',
            password='admin123!', rol='ADMIN',
        )
        self.client.force_login(self.admin)
        self.banco = BancoCuenta.objects.create(
            nombre='Santander', iban='ES9121000418450200051332',
            cuenta_contable=CuentaContable.objects.get(codigo='572'),
        )
        self.asiento = AsientoContable.objects.create(
            numero='000950', fecha='2026-11-20',
            concepto='Depósito inicial', estado='POSTEADO',
            created_by=self.admin,
        )
        MovimientoContable.objects.create(
            asiento=self.asiento, cuenta=CuentaContable.objects.get(codigo='572'),
            debe=Decimal('1000.00'), haber=Decimal('0'),
        )
        MovimientoContable.objects.create(
            asiento=self.asiento, cuenta=CuentaContable.objects.get(codigo='110'),
            debe=Decimal('0'), haber=Decimal('1000.00'),
        )
        BancoMovimiento.objects.create(
            banco_cuenta=self.banco, fecha='2026-11-20',
            concepto='Depósito inicial', tipo='INGRESO',
            importe=Decimal('1000.00'), asiento_asociado=self.asiento,
        )

    def test_no_se_anula_un_asiento_vinculado_a_banco(self):
        respuesta = self.client.post(
            reverse('accounting:asiento_anular', args=[self.asiento.pk]),
            follow=True,
        )

        self.asiento.refresh_from_db()
        self.assertEqual(self.asiento.estado, 'POSTEADO')
        self.assertContains(respuesta, 'movimientos de banco no se borran')


class BaseIVASoportadoTests(TestCase):
    """La base del IVA soportado incluye activos, existencias y gastos."""

    def setUp(self):
        from apps.accounting.models import PlanContableDefault

        PlanContableDefault.crear_plan_base()
        self.admin = User.objects.create_superuser(
            username='admin', email='admin@eurocar.local',
            password='admin123!', rol='ADMIN',
        )

    def _asiento(self, lineas, fecha='2026-11-20'):
        from apps.accounting.models import (
            AsientoContable, CuentaContable, MovimientoContable,
        )
        from apps.accounting.views import generar_numero_asiento

        asiento = AsientoContable.objects.create(
            numero=generar_numero_asiento(), fecha=fecha,
            concepto='Prueba IVA', estado='POSTEADO',
            tipo_documento='Prueba', documento_id=0,
            created_by=self.admin,
        )
        for codigo, debe, haber in lineas:
            MovimientoContable.objects.create(
                asiento=asiento, cuenta=CuentaContable.objects.get(codigo=codigo),
                debe=debe, haber=haber,
            )
        return asiento

    def test_la_base_suma_inmovilizado_existencias_y_gastos(self):
        from decimal import Decimal

        from apps.accounting.reports import calcular_libro_iva

        # Inmovilizado 214 + IVA
        self._asiento([
            ('214', Decimal('4000.00'), Decimal('0')),
            ('472', Decimal('840.00'), Decimal('0')),
            ('572', Decimal('0'), Decimal('4840.00')),
        ])
        # Repuestos 300 + IVA
        self._asiento([
            ('300', Decimal('1000.00'), Decimal('0')),
            ('472', Decimal('210.00'), Decimal('0')),
            ('572', Decimal('0'), Decimal('1210.00')),
        ])
        # Gasto 621 + IVA
        self._asiento([
            ('621', Decimal('2000.00'), Decimal('0')),
            ('472', Decimal('420.00'), Decimal('0')),
            ('572', Decimal('0'), Decimal('2420.00')),
        ])

        libro = calcular_libro_iva('2026-10-01', '2026-12-31')

        self.assertEqual(libro['iva_soportado']['total'], Decimal('1470.00'))
        self.assertEqual(
            libro['iva_soportado']['base_imponible'], Decimal('7000.00'),
        )

    def test_una_rectificativa_resta_base_y_cuota(self):
        from decimal import Decimal

        from apps.accounting.reports import calcular_libro_iva

        self._asiento([
            ('214', Decimal('4000.00'), Decimal('0')),
            ('472', Decimal('840.00'), Decimal('0')),
            ('572', Decimal('0'), Decimal('4840.00')),
        ])
        # Rectificativa (R4): devolución del activo
        self._asiento([
            ('214', Decimal('0'), Decimal('4000.00')),
            ('472', Decimal('0'), Decimal('840.00')),
            ('572', Decimal('4000.00'), Decimal('0')),
        ])

        libro = calcular_libro_iva('2026-10-01', '2026-12-31')

        self.assertEqual(libro['iva_soportado']['total'], Decimal('0'))
        self.assertEqual(libro['iva_soportado']['base_imponible'], Decimal('0'))


class BaseIVAVehiculoSubastaTests(TestCase):
    """La base del IVA de un coche de subasta excluye la adjudicación REBU."""

    def setUp(self):
        from apps.accounting.models import PlanContableDefault

        PlanContableDefault.crear_plan_base()
        self.admin = User.objects.create_superuser(
            username='admin', email='admin@eurocar.local',
            password='admin123!', rol='ADMIN',
        )

    def test_la_adjudicacion_exenta_no_entra_en_la_base_del_390(self):
        from datetime import date
        from decimal import Decimal

        from apps.accounting.models import AsientoContable, CuentaContable, MovimientoContable
        from apps.accounting.reports import calcular_libro_iva
        from apps.accounting.views import generar_numero_asiento
        from apps.vehicles.models import Vehiculo

        vehiculo = Vehiculo.objects.create(
            matricula='1234ABC', bastidor='WVWZZZ3CZWE123456',
            marca='Volkswagen', modelo='Golf', anio=2020,
            combustible='DIESEL', kilometraje=90000, tipo_dano='ACCIDENTAL',
            etiqueta_ambiental='C', estado='ADQUIRIDO',
            fecha_adquisicion=date(2026, 10, 1),
            precio_subasta=Decimal('7500.00'),      # exento REBU
            tasas_sala=Decimal('400.00'),           # sujeto
            logistica_grua=Decimal('250.00'),       # sujeto
            tipo_iva=Decimal('136.50'),             # 21% de 650
            created_by=self.admin,
        )

        # Asiento de compra tal como lo genera el ERP
        asiento = AsientoContable.objects.create(
            numero=generar_numero_asiento(), fecha='2026-10-01',
            concepto='Compra vehículo', estado='POSTEADO',
            tipo_documento='CompraVehiculo', documento_id=vehiculo.pk,
            created_by=self.admin,
        )
        MovimientoContable.objects.create(
            asiento=asiento, cuenta=CuentaContable.objects.get(codigo='310'),
            debe=vehiculo.coste_inicial, haber=Decimal('0'),
        )
        MovimientoContable.objects.create(
            asiento=asiento, cuenta=CuentaContable.objects.get(codigo='472'),
            debe=vehiculo.cuota_iva, haber=Decimal('0'),
        )
        MovimientoContable.objects.create(
            asiento=asiento, cuenta=CuentaContable.objects.get(codigo='572'),
            debe=Decimal('0'), haber=Decimal('8286.50'),
        )

        libro = calcular_libro_iva('2026-10-01', '2026-12-31')

        self.assertEqual(libro['iva_soportado']['total'], Decimal('136.50'))
        self.assertEqual(
            libro['iva_soportado']['base_imponible'], Decimal('650.00'),
        )


class ModelosRetencionesTests(TestCase):
    """Modelo 111 (trimestral) y 190 (anual) a partir de las nóminas."""

    def setUp(self):
        from datetime import date
        from decimal import Decimal

        from apps.accounting.models import PlanContableDefault

        PlanContableDefault.crear_plan_base()
        self.admin = User.objects.create_superuser(
            username='admin', email='admin@eurocar.local',
            password='admin123!', rol='ADMIN',
        )
        self.emp1 = User.objects.create_user(
            username='mecanico1', email='m1@eurocar.local',
            password='mecanico123!', rol='OPERARIO', nif='11111111H',
            first_name='Carlos', last_name='García',
        )
        self.emp2 = User.objects.create_user(
            username='mecanico2', email='m2@eurocar.local',
            password='mecanico123!', rol='OPERARIO', nif='22222222J',
            first_name='Ana', last_name='López',
        )
        from apps.payroll.models import NominaEstructura

        # T4: dos nóminas de cada uno
        for empleado, bruto, irpf in (
            (self.emp1, Decimal('1500.00'), Decimal('90.00')),
            (self.emp1, Decimal('1500.00'), Decimal('90.00')),
            (self.emp2, Decimal('1200.00'), Decimal('60.00')),
            (self.emp2, Decimal('1200.00'), Decimal('60.00')),
        ):
            NominaEstructura.objects.create(
                empleado=empleado, fecha_nomina=date(2026, 11, 30),
                salario_bruto=bruto, ss_obrera=Decimal('0'),
                ss_patronal=Decimal('0'), retencion_irpf=irpf,
                created_by=self.admin,
            )
        # T3: una nómina que NO debe entrar en el 111 del T4
        NominaEstructura.objects.create(
            empleado=self.emp1, fecha_nomina=date(2026, 8, 31),
            salario_bruto=Decimal('1500.00'), ss_obrera=Decimal('0'),
            ss_patronal=Decimal('0'), retencion_irpf=Decimal('90.00'),
            created_by=self.admin,
        )
        self.client.force_login(self.admin)

    def test_el_111_del_trimestre_suma_solo_sus_nominas(self):
        from decimal import Decimal

        from apps.accounting.retenciones import calcular_modelo_111

        datos = calcular_modelo_111(2026, 4)

        self.assertEqual(datos['num_perceptores'], 2)
        self.assertEqual(datos['total_base'], Decimal('5400.00'))
        self.assertEqual(datos['total_retencion'], Decimal('300.00'))
        filas = {f['nif']: f for f in datos['filas']}
        self.assertEqual(filas['11111111H']['retencion'], Decimal('180.00'))
        self.assertEqual(filas['22222222J']['retencion'], Decimal('120.00'))

    def test_el_120_del_trimestre_3_no_incluye_el_t4(self):
        from decimal import Decimal

        from apps.accounting.retenciones import calcular_modelo_111

        datos = calcular_modelo_111(2026, 3)
        self.assertEqual(datos['total_retencion'], Decimal('90.00'))

    def test_el_190_suma_el_ano_y_desglosa_trimestres(self):
        from decimal import Decimal

        from apps.accounting.retenciones import calcular_modelo_190

        datos = calcular_modelo_190(2026)

        self.assertEqual(datos['num_perceptores'], 2)
        self.assertEqual(datos['total_base'], Decimal('6900.00'))
        self.assertEqual(datos['total_retencion'], Decimal('390.00'))
        filas = {f['nif']: f for f in datos['filas']}
        self.assertEqual(filas['11111111H']['base'], Decimal('4500.00'))
        self.assertEqual(filas['11111111H']['trimestres'][2]['base'], Decimal('1500.00'))
        self.assertEqual(
            filas['11111111H']['trimestres'][3]['retencion'],
            Decimal('180.00'),
        )

    def test_avisa_de_los_empleados_sin_nif(self):
        from apps.accounting.retenciones import calcular_modelo_111

        self.emp2.nif = ''
        self.emp2.save(update_fields=['nif'])

        datos = calcular_modelo_111(2026, 4)

        self.assertEqual(len(datos['sin_nif']), 1)
        self.assertIn('Ana', datos['sin_nif'][0]['nombre'])

    def test_las_vistas_111_y_190_responden(self):
        respuesta = self.client.get(reverse('accounting:modelo_111'), {'anio': 2026, 'trimestre': 4})
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Modelo 111')

        respuesta = self.client.get(reverse('accounting:modelo_190'), {'anio': 2026})
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Modelo 190')

"""Gestión de usuarios dentro del ERP (/erp/usuarios/)."""
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User


class GestionUsuariosTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username='admin', email='admin@eurocar.local',
            password='admin123!', rol='ADMIN',
        )
        self.operario = User.objects.create_user(
            username='mecanico1', email='m1@eurocar.local',
            password='mecanico123!', rol='OPERARIO',
        )
        self.client.force_login(self.admin)

    def _datos(self, **extra):
        datos = {
            'username': 'vendedor2',
            'first_name': 'Ana',
            'last_name': 'Lopez',
            'email': 'v2@eurocar.local',
            'movil': '',
            'rol': 'VENDEDOR',
            'pin_kiosco': '',
            'is_active': 'on',
            'puede_eliminar': 'on',
            'salario_base_mensual': '',
            'porcentaje_ss_patronal': '31.50',
            'password': '',
            'password2': '',
        }
        datos.update(extra)
        return datos

    # ------------------------------------------------------------- listado
    def test_admin_ve_el_listado(self):
        response = self.client.get(reverse('usuarios:list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'mecanico1')

    def test_no_admin_no_puede_entrar(self):
        self.client.force_login(self.operario)
        response = self.client.get(reverse('usuarios:list'))
        self.assertRedirects(response, reverse('home'))

    def test_buscador_filtra(self):
        response = self.client.get(reverse('usuarios:list'), {'busqueda': 'mecanico'})
        self.assertContains(response, 'mecanico1')
        self.assertNotContains(response, 'admin@eurocar.local')

    # --------------------------------------------------------------- alta
    def test_crear_usuario_con_contrasena(self):
        response = self.client.post(
            reverse('usuarios:create'),
            self._datos(password='claveSegura123', password2='claveSegura123'),
        )
        self.assertEqual(response.status_code, 302)
        usuario = User.objects.get(username='vendedor2')
        self.assertTrue(usuario.check_password('claveSegura123'))
        self.assertEqual(usuario.rol, 'VENDEDOR')

    def test_crear_exige_contrasena(self):
        response = self.client.post(reverse('usuarios:create'), self._datos())
        self.assertEqual(response.status_code, 200)  # se vuelve a mostrar el formulario
        self.assertFalse(User.objects.filter(username='vendedor2').exists())

    def test_rechaza_pin_no_numerico(self):
        response = self.client.post(
            reverse('usuarios:create'),
            self._datos(pin_kiosco='12a4', password='claveSegura123', password2='claveSegura123'),
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='vendedor2').exists())

    # ------------------------------------------------------------ edicion
    def test_editar_sin_contrasena_no_la_cambia(self):
        response = self.client.post(
            reverse('usuarios:update', args=[self.operario.pk]),
            self._datos(username='mecanico1', email='m1@eurocar.local', rol='OPERARIO'),
        )
        self.assertEqual(response.status_code, 302)
        self.operario.refresh_from_db()
        self.assertTrue(self.operario.check_password('mecanico123!'))

    def test_editar_con_contrasena_la_cambia(self):
        response = self.client.post(
            reverse('usuarios:update', args=[self.operario.pk]),
            self._datos(
                username='mecanico1', email='m1@eurocar.local', rol='OPERARIO',
                password='otraClave123', password2='otraClave123',
            ),
        )
        self.assertEqual(response.status_code, 302)
        self.operario.refresh_from_db()
        self.assertTrue(self.operario.check_password('otraClave123'))

    # ---------------------------------------------------- activar/desactivar
    def test_desactivar_y_activar(self):
        self.client.post(reverse('usuarios:toggle', args=[self.operario.pk]))
        self.operario.refresh_from_db()
        self.assertFalse(self.operario.is_active)

        self.client.post(reverse('usuarios:toggle', args=[self.operario.pk]))
        self.operario.refresh_from_db()
        self.assertTrue(self.operario.is_active)

    def test_no_puede_desactivarse_a_si_mismo(self):
        self.client.post(reverse('usuarios:toggle', args=[self.admin.pk]))
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_toggle_solo_por_post(self):
        response = self.client.get(reverse('usuarios:toggle', args=[self.operario.pk]))
        self.assertEqual(response.status_code, 302)
        self.operario.refresh_from_db()
        self.assertTrue(self.operario.is_active)

    # ------------------------------------------------------------ desbloqueo
    def test_desbloquear_cuenta(self):
        self.operario.lock_account()
        self.assertTrue(self.operario.is_locked)

        self.client.post(reverse('usuarios:unlock', args=[self.operario.pk]))

        self.operario.refresh_from_db()
        self.assertFalse(self.operario.is_locked)
        self.assertEqual(self.operario.failed_login_attempts, 0)


class CrearUsuarioMaestroTests(TestCase):
    """El usuario maestro tiene control total y se puede repetir sin duplicar."""

    def test_crea_un_superusuario_con_rol_admin(self):
        from django.core.management import call_command

        from apps.accounts.models import User

        call_command(
            'crear_usuario_maestro',
            '--username', 'direccion',
            '--email', 'direccion@rcarrogil.com',
            '--nombre', 'Vicente Parra',
            '--password', 'ClaveMaestra2026!',
            verbosity=0,
        )

        usuario = User.objects.get(username='direccion')
        self.assertTrue(usuario.is_superuser)
        self.assertTrue(usuario.is_staff)
        self.assertTrue(usuario.is_active)
        self.assertEqual(usuario.rol, 'ADMIN')
        self.assertEqual(usuario.first_name, 'Vicente')
        self.assertEqual(usuario.last_name, 'Parra')
        self.assertTrue(usuario.check_password('ClaveMaestra2026!'))

    def test_no_duplica_y_asegura_permisos(self):
        from django.core.management import call_command

        from apps.accounts.models import User

        User.objects.create_user(
            username='direccion', email='', password='OtraClave123!',
            rol='VENDEDOR',
        )

        call_command(
            'crear_usuario_maestro',
            '--username', 'direccion',
            '--password', 'ClaveMaestra2026!',
            verbosity=0,
        )

        self.assertEqual(User.objects.filter(username='direccion').count(), 1)
        usuario = User.objects.get(username='direccion')
        self.assertTrue(usuario.is_superuser)
        self.assertEqual(usuario.rol, 'ADMIN')
        self.assertTrue(usuario.check_password('ClaveMaestra2026!'))

    def test_la_contrasena_generada_se_muestra_una_vez_y_sirve(self):
        from io import StringIO

        from django.core.management import call_command

        from apps.accounts.models import User

        salida = StringIO()
        call_command(
            'crear_usuario_maestro',
            '--username', 'direccion',
            '--generar',
            verbosity=0,
            stdout=salida,
        )

        usuario = User.objects.get(username='direccion')
        self.assertTrue(usuario.is_superuser)

        # La contraseña aparece en la salida (una sola vez) y valida
        lineas = [l.strip() for l in salida.getvalue().splitlines()]
        candidatas = [l for l in lineas if len(l) >= 16 and ' ' not in l]
        self.assertTrue(candidatas, lineas)
        self.assertTrue(
            any(usuario.check_password(c) for c in candidatas),
            'La contraseña mostrada no valida',
        )

    def test_rechaza_contrasenas_cortas(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError

        with self.assertRaises(CommandError):
            call_command(
                'crear_usuario_maestro',
                '--username', 'corto',
                '--password', 'corta',
                verbosity=0,
            )


class RedireccionTrasLoginTests(TestCase):
    """Un ADMIN entra al dashboard, nunca al kiosco (is_operario lo incluye)."""

    def test_el_admin_va_al_dashboard(self):
        from apps.accounts.models import User

        User.objects.create_superuser(
            username='direccion', email='direccion@rcarrogil.com',
            password='ClaveMaestra2026!', rol='ADMIN',
        )

        respuesta = self.client.post('/erp/accounts/login/', {
            'username': 'direccion',
            'password': 'ClaveMaestra2026!',
        })

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta.url, reverse('home'))
        self.assertNotIn('kiosco', respuesta.url)

    def test_el_operario_si_va_al_kiosco(self):
        from apps.accounts.models import User

        User.objects.create_user(
            username='mecanico1', email='m@eurocar.local',
            password='mecanico123!', rol='OPERARIO',
        )

        respuesta = self.client.post('/erp/accounts/login/', {
            'username': 'mecanico1',
            'password': 'mecanico123!',
        })

        self.assertEqual(respuesta.status_code, 302)
        self.assertIn('kiosco', respuesta.url)

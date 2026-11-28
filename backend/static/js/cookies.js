/* Banner de consentimiento de cookies (LSSI-CE y RGPD).
 *
 * - Solo usa localStorage (no cookies de terceros): guarda "aceptar" o
 *   "rechazar" para no volver a mostrarlo.
 * - Si en el futuro se añaden analíticas, deben cargarse SOLO con "aceptar":
 *   escuchar el evento "rcarrogil:consentimiento" con detail === 'aceptar'.
 */
(function () {
    'use strict';

    var CLAVE = 'rcarrogil_cookies';
    var VERSION = '1';

    function eleccion() {
        try {
            var datos = JSON.parse(localStorage.getItem(CLAVE) || 'null');
            if (datos && datos.version === VERSION) {
                return datos.valor;
            }
        } catch (error) { /* localStorage no disponible */ }
        return null;
    }

    function guardar(valor) {
        try {
            localStorage.setItem(CLAVE, JSON.stringify({
                version: VERSION,
                valor: valor,
                fecha: new Date().toISOString()
            }));
        } catch (error) { /* modo privado: no se guarda */ }
        document.dispatchEvent(new CustomEvent('rcarrogil:consentimiento', {
            detail: valor
        }));
    }

    function ocultar(banner) {
        banner.style.display = 'none';
        document.body.style.paddingBottom = '';
    }

    function crearBanner() {
        var banner = document.createElement('div');
        banner.id = 'banner-cookies';
        banner.setAttribute('role', 'dialog');
        banner.setAttribute('aria-live', 'polite');
        banner.setAttribute('aria-label', 'Aviso de cookies');
        banner.style.cssText = [
            'position:fixed', 'left:0', 'right:0', 'bottom:0', 'z-index:99999',
            'background:#0f172a', 'color:#f8fafc', 'padding:16px 20px',
            'box-shadow:0 -4px 16px rgba(0,0,0,.25)',
            'font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif',
            'font-size:14px', 'line-height:1.5'
        ].join(';');

        var texto = document.createElement('p');
        texto.style.cssText = 'margin:0 0 12px 0;max-width:900px;';
        texto.innerHTML =
            'Usamos cookies técnicas necesarias para el funcionamiento de la web ' +
            '(por ejemplo, recordar esta elección). No instalamos cookies ' +
            'analíticas ni publicitarias. Puede informarse en la ' +
            '<a href="/legal/cookies/" style="color:#93c5fd;">política de cookies</a>, ' +
            'la <a href="/legal/privacidad/" style="color:#93c5fd;">política de privacidad</a> ' +
            'y el <a href="/legal/aviso-legal/" style="color:#93c5fd;">aviso legal</a>.';

        var botones = document.createElement('div');
        botones.style.cssText = 'display:flex;gap:10px;flex-wrap:wrap;';

        function boton(etiqueta, fondo, color, valor) {
            var b = document.createElement('button');
            b.type = 'button';
            b.textContent = etiqueta;
            b.style.cssText = [
                'padding:9px 18px', 'border-radius:8px', 'cursor:pointer',
                'font-weight:600', 'font-size:14px', 'border:1px solid ' + color,
                'background:' + fondo, 'color:' + color
            ].join(';');
            b.addEventListener('click', function () {
                guardar(valor);
                ocultar(banner);
                banner.remove();
            });
            return b;
        }

        botones.appendChild(boton('Aceptar', '#2563eb', '#ffffff', 'aceptar'));
        botones.appendChild(boton('Rechazar', 'transparent', '#f8fafc', 'rechazar'));

        banner.appendChild(texto);
        banner.appendChild(botones);
        document.body.appendChild(banner);
        document.body.style.paddingBottom = '120px';
    }

    if (eleccion() === null) {
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', crearBanner);
        } else {
            crearBanner();
        }
    }
})();

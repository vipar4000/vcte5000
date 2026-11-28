/* Botones de impresión: window.print sin scripts en línea (CSP). */
(function () {
    'use strict';
    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-imprimir]');
        if (!boton) return;
        evento.preventDefault();
        window.print();
    });
})();

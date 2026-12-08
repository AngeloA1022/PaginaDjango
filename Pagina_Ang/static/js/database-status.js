(() => {
    const status = document.querySelector('[data-database-status]');
    if (!status) {
        return;
    }

    const title = status.querySelector('[data-status-title]');
    const message = status.querySelector('[data-status-message]');
    const unavailableMessage = 'La base de datos no está disponible. Las páginas y el catálogo local siguen accesibles; algunas operaciones quedarán pendientes hasta que vuelva la conexión.';

    async function updateStatus() {
        let available = false;

        try {
            const response = await fetch(status.dataset.statusUrl, {
                headers: { Accept: 'application/json' },
                cache: 'no-store',
            });
            if (!response.ok) {
                throw new Error(`Estado de base de datos: HTTP ${response.status}`);
            }

            const result = await response.json();
            if (typeof result.disponible !== 'boolean') {
                throw new Error('La respuesta del estado de base de datos no es válida.');
            }
            available = result.disponible;
        } catch (error) {
            console.error('No se pudo comprobar el estado de la base de datos.', error);
        }

        title.textContent = available ? 'Base de datos disponible' : 'Modo sin conexión';
        message.textContent = available
            ? 'La conexión con la base de datos está activa.'
            : unavailableMessage;

        window.setTimeout(updateStatus, 5000);
    }

    updateStatus();
})();

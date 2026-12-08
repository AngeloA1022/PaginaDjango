(() => {
    const status = document.querySelector('[data-database-status]');
    if (!status) {
        return;
    }

    const title = status.querySelector('[data-status-title]');
    const message = status.querySelector('[data-status-message]');
    const unavailableMessage = 'La base de datos no está disponible. Las páginas y el catálogo local siguen accesibles; algunas operaciones quedarán pendientes hasta que vuelva la conexión.';
    const checkInterval = 1000;
    const requestTimeout = 2000;

    async function updateStatus() {
        let available = false;
        const controller = new AbortController();
        const timeoutId = window.setTimeout(() => controller.abort(), requestTimeout);

        try {
            const response = await fetch(status.dataset.statusUrl, {
                headers: { Accept: 'application/json' },
                cache: 'no-store',
                signal: controller.signal,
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
        } finally {
            window.clearTimeout(timeoutId);
        }

        title.textContent = available ? 'Base de datos disponible' : 'Base de datos no disponible';
        message.textContent = available
            ? 'La conexión con la base de datos está activa.'
            : unavailableMessage;

        window.setTimeout(updateStatus, checkInterval);
    }

    updateStatus();
})();

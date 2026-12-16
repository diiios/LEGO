(() => {
    const storageKey = 'lego-color-theme';
    const preference = window.matchMedia('(prefers-color-scheme: dark)');
    const root = document.documentElement;
    let savedTheme;

    try {
        savedTheme = localStorage.getItem(storageKey);
    } catch {
        // The switch still works for the current page if storage is unavailable.
    }

    function applyTheme() {
        const dark = savedTheme === 'dark' || (savedTheme !== 'light' && preference.matches);
        root.dataset.bsTheme = dark ? 'dark' : 'light';
        for (const button of document.querySelectorAll('[data-theme-toggle]')) {
            button.setAttribute('aria-pressed', String(dark));
            const icon = button.querySelector('i');
            icon.classList.toggle('fa-moon', !dark);
            icon.classList.toggle('fa-sun', dark);
        }
    }

    applyTheme();
    document.addEventListener('DOMContentLoaded', applyTheme);
    preference.addEventListener('change', applyTheme);

    window.addEventListener('storage', (event) => {
        if (event.key === storageKey || event.key === null) {
            savedTheme = event.newValue;
            applyTheme();
        }
    });

    document.addEventListener('click', (event) => {
        if (!event.target.closest('[data-theme-toggle]')) return;
        savedTheme = root.dataset.bsTheme === 'dark' ? 'light' : 'dark';
        try {
            localStorage.setItem(storageKey, savedTheme);
        } catch {
            // Keep the selected theme in memory for the current page.
        }
        applyTheme();
    });
})();

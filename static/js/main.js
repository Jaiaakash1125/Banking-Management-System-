document.addEventListener("DOMContentLoaded", () => {
    const menuToggle = document.getElementById("menuToggle");
    const sidebar = document.getElementById("sidebar");
    const sidebarOverlay = document.getElementById("sidebarOverlay");

    const closeSidebar = () => {
        if (sidebar && sidebarOverlay) {
            sidebar.classList.remove("open");
            sidebarOverlay.classList.remove("active");
            if (menuToggle) {
                menuToggle.setAttribute("aria-expanded", "false");
            }
        }
    };

    if (menuToggle && sidebar && sidebarOverlay) {
        menuToggle.addEventListener("click", () => {
            const isOpen = sidebar.classList.toggle("open");
            sidebarOverlay.classList.toggle("active", isOpen);
            menuToggle.setAttribute("aria-expanded", isOpen ? "true" : "false");
        });

        sidebarOverlay.addEventListener("click", closeSidebar);
    }

    // Dismissible flash notifications
    document.querySelectorAll(".alert-close").forEach((button) => {
        button.addEventListener("click", () => {
            const alertBox = button.closest(".alert");
            if (alertBox) {
                alertBox.remove();
            }
        });
    });

    // Quick amount preset buttons on Deposit / Withdrawal pages
    const amountInput = document.getElementById("amount");
    if (amountInput) {
        document.querySelectorAll(".btn-preset").forEach((presetBtn) => {
            presetBtn.addEventListener("click", () => {
                const value = presetBtn.getAttribute("data-amount");
                if (value) {
                    amountInput.value = value;
                    amountInput.focus();
                }
            });
        });
    }

    // Copy account number helper on Dashboard
    document.querySelectorAll(".btn-copy").forEach((copyBtn) => {
        copyBtn.addEventListener("click", async () => {
            const targetId = copyBtn.getAttribute("data-copy-target");
            const targetEl = targetId ? document.getElementById(targetId) : null;
            if (!targetEl) {
                return;
            }
            const textToCopy = targetEl.textContent.trim();
            try {
                await navigator.clipboard.writeText(textToCopy);
                const originalLabel = copyBtn.textContent;
                copyBtn.textContent = "Copied";
                setTimeout(() => {
                    copyBtn.textContent = originalLabel;
                }, 1500);
            } catch {
                // Clipboard API unavailable in non-HTTPS contexts
            }
        });
    });
});

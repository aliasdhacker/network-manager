// Initialize Bootstrap popovers for assigned IP grid cells
document.addEventListener('DOMContentLoaded', function() {
    var popoverTriggerList = [].slice.call(
        document.querySelectorAll('[data-bs-toggle="popover"]')
    );
    popoverTriggerList.forEach(function(el) {
        new bootstrap.Popover(el, {
            placement: 'top',
            container: 'body',
        });
    });

    // Close popovers when clicking elsewhere
    document.addEventListener('click', function(e) {
        if (!e.target.classList.contains('ip-cell')) {
            popoverTriggerList.forEach(function(el) {
                var popover = bootstrap.Popover.getInstance(el);
                if (popover) popover.hide();
            });
        }
    });

    // Click handler for free IP cells → open quick-assign modal
    document.querySelectorAll('.ip-cell.status-free').forEach(function(cell) {
        cell.addEventListener('click', function(e) {
            e.stopPropagation();
            var ip = this.getAttribute('data-ip');
            if (!ip) return;

            // Close any open popovers first
            popoverTriggerList.forEach(function(el) {
                var popover = bootstrap.Popover.getInstance(el);
                if (popover) popover.hide();
            });

            // Pre-fill the modal fields
            var fld = function(id) { return document.getElementById(id); };
            fld('assignIp').value = ip;
            fld('assignHostname').value = '';
            fld('assignMac').value = '';
            fld('assignType').value = 'allocated';
            fld('assignDns').value = '';
            fld('assignDesc').value = '';

            var errDiv = fld('assignError');
            if (errDiv) errDiv.classList.add('d-none');

            var btn = fld('assignSubmitBtn');
            if (btn) {
                btn.disabled = false;
                btn.innerHTML = '<i class="bi bi-check-lg"></i> Assign';
            }

            // Get or create modal instance and show it
            var modalEl = document.getElementById('quickAssignModal');
            var modal = bootstrap.Modal.getOrCreateInstance(modalEl);
            modal.show();
        });
    });

    // Focus hostname field whenever the modal finishes opening
    var modalEl = document.getElementById('quickAssignModal');
    if (modalEl) {
        modalEl.addEventListener('shown.bs.modal', function() {
            var el = document.getElementById('assignHostname');
            if (el) el.focus();
        });
    }
});

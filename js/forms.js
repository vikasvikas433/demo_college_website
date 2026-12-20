(function () {
  'use strict';

  const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

  function getApiBase() {
    const { protocol, hostname, port } = window.location;
    if (protocol === 'file:') {
      return 'http://127.0.0.1:8000';
    }
    if ((hostname === '127.0.0.1' || hostname === 'localhost') && port && false) {
      return 'http://127.0.0.1:8000';
    }
    return '';
  }

  function isValidPhone(phone) {
    const digits = String(phone || '').replace(/\D/g, '');
    return digits.length >= 7 && digits.length <= 15;
  }

  const FORM_CONFIGS = {
    'admission-form': {
      endpoint: '/api/admissions',
      busyLabel: 'Submitting Inquiry...',
      validate(data) {
        const errors = {};
        if (!data.full_name || data.full_name.trim().length < 2) {
          errors.full_name = 'Please enter your full name (at least 2 characters).';
        }
        if (!data.email || !EMAIL_REGEX.test(data.email.trim())) {
          errors.email = 'Please enter a valid email address.';
        }
        if (!isValidPhone(data.phone)) {
          errors.phone = 'Please enter a valid phone number (7–15 digits).';
        }
        if (!data.program) {
          errors.program = 'Please select your preferred program.';
        }
        return errors;
      }
    },
    'contact-form': {
      endpoint: '/api/contact',
      busyLabel: 'Sending Message...',
      validate(data) {
        const errors = {};
        if (!data.name || data.name.trim().length < 2) {
          errors.name = 'Please enter your name (at least 2 characters).';
        }
        if (!data.email || !EMAIL_REGEX.test(data.email.trim())) {
          errors.email = 'Please enter a valid email address.';
        }
        if (!data.message || data.message.trim().length < 5) {
          errors.message = 'Please enter a message (at least 5 characters).';
        }
        return errors;
      }
    }
  };

  function getOrCreateStatusBox(form) {
    let statusBox = form.querySelector('.form-status');
    if (!statusBox) {
      statusBox = document.createElement('div');
      statusBox.className = 'form-status';
      statusBox.setAttribute('role', 'status');
      statusBox.setAttribute('aria-live', 'polite');
      form.prepend(statusBox);
    }
    return statusBox;
  }

  function showStatus(form, type, text, includeRecordsLink = false) {
    const statusBox = getOrCreateStatusBox(form);
    statusBox.className = `form-status ${type}`;
    statusBox.textContent = '';

    const msgSpan = document.createElement('span');
    msgSpan.textContent = text;
    statusBox.appendChild(msgSpan);

    if (includeRecordsLink) {
      const link = document.createElement('a');
      link.href = 'submissions.html';
      link.textContent = ' View stored submissions →';
      link.className = 'status-link';
      statusBox.appendChild(link);
    }
  }

  function clearStatus(form) {
    const statusBox = form.querySelector('.form-status');
    if (statusBox) {
      statusBox.className = 'form-status';
      statusBox.textContent = '';
    }
  }

  function clearFieldErrors(form) {
    form.querySelectorAll('.is-invalid').forEach((el) => el.classList.remove('is-invalid'));
    form.querySelectorAll('.field-error').forEach((el) => el.remove());
  }

  function clearSingleFieldError(field) {
    field.classList.remove('is-invalid');
    const group = field.closest('.form-group');
    if (!group) return;
    const err = group.querySelector('.field-error');
    if (err) err.remove();
  }

  function applyFieldErrors(form, errors) {
    let firstInvalid = null;
    Object.entries(errors).forEach(([fieldName, message]) => {
      const field = form.elements.namedItem(fieldName);
      if (!field) return;
      field.classList.add('is-invalid');
      if (!firstInvalid) firstInvalid = field;

      const group = field.closest('.form-group');
      if (group) {
        const err = document.createElement('small');
        err.className = 'field-error';
        err.textContent = message;
        group.appendChild(err);
      }
    });

    if (firstInvalid && typeof firstInvalid.focus === 'function') {
      firstInvalid.focus();
    }
  }

  function serializeForm(form) {
    const payload = {};
    const formData = new FormData(form);
    for (const [key, value] of formData.entries()) {
      payload[key] = typeof value === 'string' ? value.trim() : value;
    }
    return payload;
  }

  function attachFormHandler(form, config) {
    form.setAttribute('novalidate', '');
    const submitBtn = form.querySelector('button[type="submit"]');
    const defaultBtnLabel = submitBtn ? submitBtn.textContent : '';

    form.addEventListener('input', (event) => {
      if (event.target && event.target.name) {
        clearSingleFieldError(event.target);
      }
    });

    form.addEventListener('change', (event) => {
      if (event.target && event.target.name) {
        clearSingleFieldError(event.target);
      }
    });

    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      clearFieldErrors(form);
      clearStatus(form);

      const payload = serializeForm(form);
      const clientErrors = config.validate(payload);

      if (Object.keys(clientErrors).length > 0) {
        applyFieldErrors(form, clientErrors);
        showStatus(form, 'error', 'Please fill in all required fields accurately.');
        return;
      }

      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = config.busyLabel;
      }

      const apiBase = getApiBase();

      try {
        const response = await fetch(`${apiBase}${config.endpoint}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        });

        const result = await response.json().catch(() => ({}));

        if (!response.ok || !result.success) {
          if (result.errors) {
            applyFieldErrors(form, result.errors);
          }
          showStatus(
            form,
            'error',
            result.message || `Server returned HTTP ${response.status}. Make sure the FastAPI server is running (python main.py).`
          );
          return;
        }

        form.reset();
        showStatus(form, 'success', result.message || 'Submitted and saved successfully.', true);
      } catch {
        showStatus(
          form,
          'error',
          'Could not reach the FastAPI server at http://127.0.0.1:8000. Run "python main.py" and try again.'
        );
      } finally {
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = defaultBtnLabel;
        }
      }
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    Object.entries(FORM_CONFIGS).forEach(([formId, config]) => {
      const form = document.getElementById(formId);
      if (form) {
        attachFormHandler(form, config);
      }
    });
  });
})();

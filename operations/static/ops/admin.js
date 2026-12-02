/**
 * Operations panel enhancements.
 *
 * The menu drawer on narrow screens, the dialogs for plan and limit changes,
 * and closing menus on an outside click.
 */
(() => {
  const ready = (fn) =>
    document.readyState === 'loading'
      ? document.addEventListener('DOMContentLoaded', fn)
      : fn();

  ready(() => {
    // The sidebar as a drawer below 960px.
    const toggle = document.querySelector('[data-nav-toggle]');
    const setNav = (open) => {
      document.body.classList.toggle('nav-open', open);
      toggle?.setAttribute('aria-expanded', String(open));
      if (open) document.querySelector('#sidebar .nav-link')?.focus();
    };
    toggle?.addEventListener('click', () => setNav(!document.body.classList.contains('nav-open')));
    document.querySelectorAll('[data-nav-close]').forEach((el) =>
      el.addEventListener('click', () => setNav(false))
    );
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && document.body.classList.contains('nav-open')) {
        setNav(false);
        toggle?.focus();
      }
    });

    // A button names the dialog it opens; the backdrop and Cancel close it.
    document.querySelectorAll('[data-dialog-open]').forEach((button) => {
      const dialog = document.getElementById(button.dataset.dialogOpen);
      if (!dialog || typeof dialog.showModal !== 'function') return;
      button.addEventListener('click', () => dialog.showModal());
    });
    document.querySelectorAll('dialog').forEach((dialog) => {
      dialog.addEventListener('click', (event) => {
        if (event.target === dialog) dialog.close();
      });
      dialog.querySelectorAll('[data-dialog-close]').forEach((button) =>
        button.addEventListener('click', () => dialog.close())
      );
    });

    // The new post: what it will look like in Telegram, as it is written.
    const compose = document.querySelector('[data-post-compose]');
    if (compose) {
      const field = (name) => compose.querySelector(`[data-preview-source="${name}"]`);
      const shown = (name) => compose.querySelector(`[data-preview="${name}"]`);
      const text = field('text');
      const label = field('button');
      const image = field('image');
      const button = shown('button');
      const picture = shown('image');
      const fileName = compose.querySelector('[data-file-name]');
      const noFile = fileName?.textContent || '';
      // "👌 Got it — in each person's language": the preview shows the words before the dash.
      const plain = (value) => (value || '').split(' — ')[0];
      const update = () => {
        shown('text').textContent = text.value;
        const action = compose.querySelector('[data-preview-source="action"]:checked')?.value || 'thanks';
        button.textContent = label.value.trim() || plain(action === 'invite' ? button.dataset.defaultInvite : button.dataset.defaultThanks);
      };
      [text, label].forEach((input) => input?.addEventListener('input', update));
      compose.querySelectorAll('[data-preview-source="action"]').forEach((input) => input.addEventListener('change', update));
      let objectUrl = '';
      image?.addEventListener('change', () => {
        if (objectUrl) URL.revokeObjectURL(objectUrl);
        const file = image.files?.[0];
        objectUrl = file ? URL.createObjectURL(file) : '';
        picture.hidden = !file;
        if (file) picture.src = objectUrl;
        else picture.removeAttribute('src');
        fileName.textContent = file ? file.name : noFile;
      });
      // The list of people is asked for only when the post goes to specific people.
      const people = compose.querySelector('[data-people]');
      const audience = () => {
        const chosen = compose.querySelector('[data-audience]:checked')?.value;
        if (people) people.hidden = chosen !== 'usernames';
      };
      compose.querySelectorAll('[data-audience]').forEach((input) => input.addEventListener('change', audience));
      update();
      audience();
    }

    // Menus built on <details> close when you click elsewhere.
    document.addEventListener('click', (event) => {
      document.querySelectorAll('details.language-menu[open], details.more-filters[open]').forEach((menu) => {
        if (!menu.contains(event.target)) menu.removeAttribute('open');
      });
    });
  });
})();

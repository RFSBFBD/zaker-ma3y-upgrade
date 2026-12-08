/* Runs before the first paint, from index.html.
   Same keys as the app (nb.mode / nb.palette / nb.lang), so the page never opens on the wrong colour and
   then flips. It has to be a classic blocking script in <head>, and it has to be a separate file: the
   Content-Security-Policy is script-src 'self' with no 'unsafe-inline'. */
(function () {
      try {
        var d = document.documentElement;
        var p = localStorage.getItem('nb.palette');
        if (p === 'night' || p === 'rose') d.setAttribute('data-palette', p);
        var m = localStorage.getItem('nb.mode');
        if (m === 'dark') d.setAttribute('data-theme', 'dark');
        else if (m === 'light') d.removeAttribute('data-theme');
        else if (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) d.setAttribute('data-theme', 'dark');
        var l = localStorage.getItem('nb.lang');
        if (l === 'en') { d.lang = 'en'; d.dir = 'ltr'; }
      } catch (e) { /* متجر مقفول: نكمل بالافتراضي */ }
    })();

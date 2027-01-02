/* ============================================================
   Дозиметр-радиометр — интерактив сайта-документации
   Без зависимостей, без сборки. Работает по file://
   ============================================================ */
(function () {
  'use strict';

  /* ---------- 1. Тема (тёмная / светлая) ---------- */

  var themeBtn = document.getElementById('themeBtn');
  var root = document.documentElement;

  function applyTheme(theme) {
    root.setAttribute('data-theme', theme);
    if (themeBtn) {
      themeBtn.setAttribute('aria-pressed', theme === 'light' ? 'true' : 'false');
      themeBtn.textContent = theme === 'light' ? '☀ Светлая' : '◐ Тёмная';
    }
    try { localStorage.setItem('dosimeter-theme', theme); } catch (e) { /* file:// может блокировать */ }
  }

  var savedTheme = null;
  try { savedTheme = localStorage.getItem('dosimeter-theme'); } catch (e) { /* игнорируем */ }

  applyTheme(savedTheme === 'light' ? 'light' : 'dark');

  if (themeBtn) {
    themeBtn.addEventListener('click', function () {
      applyTheme(root.getAttribute('data-theme') === 'light' ? 'dark' : 'light');
    });
  }

  /* ---------- 2. Мобильное меню ---------- */

  var sidebar = document.getElementById('sidebar');
  var menuBtn = document.getElementById('menuBtn');
  var scrim = document.getElementById('scrim');

  function closeMenu() {
    if (sidebar) sidebar.classList.remove('open');
    if (scrim) scrim.classList.remove('show');
  }

  if (menuBtn && sidebar) {
    menuBtn.addEventListener('click', function () {
      sidebar.classList.toggle('open');
      if (scrim) scrim.classList.toggle('show', sidebar.classList.contains('open'));
    });
  }

  if (scrim) scrim.addEventListener('click', closeMenu);

  var navLinks = Array.prototype.slice.call(document.querySelectorAll('#nav a'));
  navLinks.forEach(function (a) { a.addEventListener('click', closeMenu); });

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') closeMenu();
  });

  /* ---------- 3. Подсветка активного раздела (scroll spy) ---------- */

  var sections = navLinks
    .map(function (a) { return document.querySelector(a.getAttribute('href')); })
    .filter(Boolean);

  function setActive(id) {
    navLinks.forEach(function (a) {
      a.classList.toggle('active', a.getAttribute('href') === '#' + id);
    });
  }

  if ('IntersectionObserver' in window && sections.length) {
    var visible = Object.create(null);
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        visible[en.target.id] = en.isIntersecting ? en.intersectionRatio : 0;
      });

      var bestId = null;
      var bestRatio = 0;
      sections.forEach(function (s) {
        var r = visible[s.id] || 0;
        if (r > bestRatio) { bestRatio = r; bestId = s.id; }
      });
      if (bestId) setActive(bestId);
      else if (window.scrollY < 200) setActive('overview');
    }, {
      rootMargin: '-72px 0px -55% 0px',
      threshold: [0, 0.1, 0.25, 0.5, 0.75, 1]
    });

    sections.forEach(function (s) { observer.observe(s); });
  }

  /* ---------- 4. Переключатель состояний OLED ---------- */

  var stateBtns = Array.prototype.slice.call(document.querySelectorAll('.state-btn'));
  var stateGroups = Array.prototype.slice.call(document.querySelectorAll('.o-st'));

  function showState(name) {
    stateGroups.forEach(function (g) {
      g.classList.toggle('active', g.getAttribute('data-state') === name);
    });
    stateBtns.forEach(function (b) {
      b.setAttribute('aria-pressed', b.getAttribute('data-state') === name ? 'true' : 'false');
    });
  }

  stateBtns.forEach(function (btn) {
    btn.addEventListener('click', function () {
      showState(btn.getAttribute('data-state'));
    });
  });

  /* ---------- 5. Калькулятор ---------- */

  var COUNTER_MAX   = 65535;    // 16-битный регистр 0x09
  var POLL_INTERVAL = 1;        // секунда — период опроса из архитектуры
  var FACTORY_SENS  = 105;      // заводское значение регистра 0x12 (чужие трубки)

  // Граничные темпы счёта, выведенные из даташитных пределов 14,4 и 144 000 мкР/ч
  // при чувствительности 105 имп/мкР. Обратите внимание на разные единицы времени.
  var LOWER_PULSES_PER_HOUR = 14.4 * FACTORY_SENS;          // 1512 имп/ч
  var UPPER_PULSES_PER_SEC  = 144000 * FACTORY_SENS / 3600; // 4200 имп/с

  var MIN_EXP = 1;   // 10 мкР/ч — нижняя граница шкалы ползунка
  var MAX_EXP = 6;   // 1 000 000 мкР/ч — заведомо выше диапазона

  var range      = document.getElementById('calcRange');
  var sensRange  = document.getElementById('sensRange');
  var elRad      = document.getElementById('calcRad');
  var elPps      = document.getElementById('calcPps');
  var elOverflow = document.getElementById('calcOverflow');
  var elMargin   = document.getElementById('calcMargin');
  var elBadge    = document.getElementById('calcBadge');
  var elNote     = document.getElementById('calcNote');
  var elWarn     = document.getElementById('calcWarn');
  var elRangeOut = document.getElementById('calcRangeOut');
  var elSensVal  = document.getElementById('sensValue');
  var elTick     = document.getElementById('rangeTick');
  var elTickLbl  = document.getElementById('tickLabel');
  var elSensTick = document.getElementById('sensTick');
  var elSensTickLbl = document.getElementById('sensTickLabel');

  // Ставит метку на шкале и привязывает к ней подпись: у правого края
  // подпись выравнивается по правому краю метки, чтобы не вылезти за блок.
  function placeTick(tickEl, labelEl, pct) {
    if (tickEl) tickEl.style.left = pct + '%';
    if (labelEl) {
      labelEl.style.left = pct + '%';
      labelEl.style.transform = pct > 60 ? 'translateX(-100%)' : 'translateX(0)';
    }
  }

  function sliderToRad(v) {
    var t = v / 1000;
    return Math.pow(10, MIN_EXP + t * (MAX_EXP - MIN_EXP));
  }

  function radToSliderPos(rad) {
    var e = Math.log(rad) / Math.LN10;
    return Math.max(0, Math.min(100, (e - MIN_EXP) / (MAX_EXP - MIN_EXP) * 100));
  }

  function fmtNum(value, digits) {
    return value.toLocaleString('ru-RU', {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits
    });
  }

  function fmtDuration(sec) {
    if (sec < 60) return fmtNum(sec, sec < 10 ? 1 : 0) + ' с';
    if (sec < 3600) return fmtNum(sec / 60, 0) + ' мин';
    if (sec < 86400) return fmtNum(sec / 3600, sec / 3600 < 10 ? 1 : 0) + ' ч';
    return fmtNum(sec / 86400, 1) + ' сут';
  }

  function lowerBound(sens) { return LOWER_PULSES_PER_HOUR / sens; }
  function upperBound(sens) { return UPPER_PULSES_PER_SEC * 3600 / sens; }

  function updateCalc() {
    if (!range || !elRad) return;

    var sens = sensRange ? Number(sensRange.value) : 67;
    var rad  = sliderToRad(Number(range.value));

    var pps      = rad * sens / 3600;
    var overflow = COUNTER_MAX / pps;
    var margin   = overflow / POLL_INTERVAL;

    var lo = lowerBound(sens);
    var hi = upperBound(sens);

    elRad.innerHTML = fmtNum(rad, rad < 100 ? 1 : 0) + '<small>мкР/ч</small>';
    elPps.textContent = fmtNum(pps, pps < 10 ? 2 : 0);
    elOverflow.textContent = fmtDuration(overflow);
    elMargin.textContent = '×' + fmtNum(Math.round(margin), 0);

    if (elSensVal) elSensVal.textContent = String(sens);
    if (elRangeOut) {
      elRangeOut.textContent = fmtNum(lo, lo < 100 ? 1 : 0) + ' … ' + fmtNum(hi, 0);
    }

    // метка верхней границы на шкале мощности дозы
    placeTick(elTick, elTickLbl, radToSliderPos(hi));
    if (elTickLbl) elTickLbl.textContent = '▲ предел ~' + fmtNum(hi, 0) + ' мкР/ч';

    // метка заводского значения 105 на шкале чувствительности (диапазон 60…110)
    placeTick(elSensTick, elSensTickLbl, (FACTORY_SENS - 60) / 50 * 100);

    // запас по переполнению
    if (elBadge) {
      var cls, text;
      if (margin < 10) {
        cls = 'danger'; text = 'импульсы будут теряться';
      } else if (margin < 30) {
        cls = 'warn'; text = 'запас уменьшается';
      } else {
        cls = 'ok'; text = 'запас есть';
      }
      elBadge.className = 'badge ' + cls;
      elBadge.textContent = text;
    }

    // предупреждение о калибровке
    if (elWarn) {
      var factor = sens / FACTORY_SENS;   // во сколько раз реальность отличается от 0x12
      var diffPct = Math.abs(1 - factor) * 100;
      var html;

      if (diffPct < 0.5) {
        elWarn.className = 'calc-warn ok show';
        html = '<div class="cw-title">Совпадает с заводским</div>' +
               'Чувствительность равна заводскому значению <code>0x12</code> = 105 имп/мкР. ' +
               'Для СБМ-20 это означало бы, что калибровка не выполнена — ' +
               'подвиньте ползунок в диапазон 60–75.';
      } else if (factor < 1) {
        elWarn.className = 'calc-warn danger show';
        html = '<div class="cw-title">Показания будут занижены на ' + fmtNum(diffPct, 0) + '%</div>' +
               'Реальная чувствительность трубки — <strong>' + sens + ' имп/мкР</strong>, ' +
               'а в регистре <code>0x12</code> осталось заводское <strong>105</strong>. ' +
               'Модуль поделит на 105 вместо ' + sens + ' и покажет ' +
               '<strong>' + fmtNum(factor * 100, 0) + '%</strong> от истинного значения.';
      } else {
        elWarn.className = 'calc-warn danger show';
        html = '<div class="cw-title">Показания будут завышены на ' + fmtNum(diffPct, 0) + '%</div>' +
               'Реальная чувствительность выше заводского значения ' +
               '<code>0x12</code> = 105, поэтому без калибровки модуль будет завышать показания.';
      }
      elWarn.innerHTML = html;
    }

    // пояснение по диапазону
    if (elNote) {
      var outside = rad > hi;
      if (outside) {
        elNote.innerHTML =
          'Значение <strong>' + fmtNum(rad, 0) + ' мкР/ч</strong> выходит за оценочную ' +
          'верхнюю границу для этой чувствительности (' + fmtNum(hi, 0) + ' мкР/ч) — ' +
          'в реальности такой фон модуль корректно не измерит.';
      } else {
        elNote.innerHTML =
          'Границы диапазона пересчитаны переносом даташитных темпов счёта ' +
          '(0,42 и 4200 имп/с) на чувствительность ' + sens + ' имп/мкР. ' +
          'Это <strong>оценка</strong>: фактическое мёртвое время и плато СБМ-20 ' +
          'могут дать другие границы.';
      }
    }
  }

  if (range) {
    range.addEventListener('input', updateCalc);
    if (sensRange) sensRange.addEventListener('input', updateCalc);
    updateCalc();
  }
})();

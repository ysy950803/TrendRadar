/* ==========================================================================
   TrendRadar Custom Interactions (Non-intrusive Pages Enhancement)
   1. 导出主按钮 (.save-btn) 内联二次确认，防止误触
   2. 导出右侧小三角 (.save-dropdown-trigger) 点击切换下拉菜单显示/隐藏
   ========================================================================== */
(function () {
    'use strict';

    var CONFIRM_TIMEOUT_MS = 3000;

    function initExportInteractions() {
        var group = document.querySelector('.save-btn-group');
        if (!group || group.dataset.customExportBound === '1') return;
        group.dataset.customExportBound = '1';

        var saveBtn = group.querySelector('.save-btn');
        var trigger = group.querySelector('.save-dropdown-trigger');
        var menu = group.querySelector('.save-dropdown-menu');

        // ---- 1. 下拉菜单点击开关 ----
        var isMenuOpen = false;

        function setMenuOpen(open) {
            isMenuOpen = Boolean(open);
            group.classList.toggle('is-open', isMenuOpen);
            if (trigger) {
                trigger.setAttribute('aria-expanded', String(isMenuOpen));
            }
        }

        if (trigger && menu) {
            trigger.setAttribute('type', 'button');
            trigger.setAttribute('aria-haspopup', 'true');
            trigger.setAttribute('aria-expanded', 'false');
            trigger.setAttribute('aria-label', '展开或收起更多导出选项');

            // 包裹小三角字符以支持平滑旋转动效
            if (!trigger.querySelector('.save-dropdown-caret')) {
                var caretText = (trigger.textContent || '▾').trim() || '▾';
                trigger.textContent = '';
                var caretSpan = document.createElement('span');
                caretSpan.className = 'save-dropdown-caret';
                caretSpan.textContent = caretText;
                trigger.appendChild(caretSpan);
            }

            trigger.addEventListener('click', function (e) {
                e.preventDefault();
                e.stopPropagation();
                resetConfirm();
                setMenuOpen(!isMenuOpen);
            });

            // 点击菜单项后自动收起菜单（不阻断原有导出 onclick）
            menu.addEventListener('click', function (e) {
                if (e.target.closest('.save-dropdown-item')) {
                    setMenuOpen(false);
                }
            });
        }

        // ---- 2. 主按钮内联二次确认 ----
        var confirming = false;
        var confirmTimer = null;
        var originalHTML = saveBtn ? saveBtn.innerHTML : '';

        function resetConfirm() {
            if (!saveBtn || !confirming) return;
            confirming = false;
            if (confirmTimer) {
                clearTimeout(confirmTimer);
                confirmTimer = null;
            }
            saveBtn.classList.remove('is-confirming');
            saveBtn.innerHTML = originalHTML;
            saveBtn.removeAttribute('aria-label');
        }

        if (saveBtn) {
            // 捕获阶段拦截，早于内联 onclick="saveAsImage(event)" 执行
            saveBtn.addEventListener('click', function (e) {
                if (saveBtn.disabled) return;

                if (!confirming) {
                    e.preventDefault();
                    e.stopImmediatePropagation();

                    setMenuOpen(false);
                    originalHTML = saveBtn.innerHTML;
                    confirming = true;
                    saveBtn.classList.add('is-confirming');
                    saveBtn.textContent = '确认导出?';
                    saveBtn.setAttribute('aria-label', '再次点击确认导出整页截图');

                    confirmTimer = setTimeout(resetConfirm, CONFIRM_TIMEOUT_MS);
                    return;
                }

                // 已处于确认态：先恢复按钮原始内容再放行，
                // 这样原版 saveAsImage() 记录的 originalHTML 是“导出”而非“确认导出?”
                resetConfirm();
                setMenuOpen(false);
            }, true);
        }

        // 点击组件外部区域时，关闭菜单并取消二次确认
        document.addEventListener('click', function (e) {
            if (!group.contains(e.target)) {
                if (isMenuOpen) setMenuOpen(false);
                if (confirming) resetConfirm();
            }
        });

        // 按 Esc 键关闭菜单并取消二次确认
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape') {
                if (isMenuOpen) setMenuOpen(false);
                if (confirming) resetConfirm();
            }
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initExportInteractions);
    } else {
        initExportInteractions();
    }
})();

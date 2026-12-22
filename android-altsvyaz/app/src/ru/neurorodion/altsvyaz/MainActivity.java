package ru.neurorodion.altsvyaz;

import android.app.Activity;
import android.content.Context;
import android.graphics.Typeface;
import android.os.Bundle;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.animation.AlphaAnimation;
import android.view.animation.Animation;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.List;

/**
     * Главная активность «АльтСвязь».
     *
     * Строгое разделение вкладок по флагу CONFIG.RUSTORE_BUILD:
     *  - RuStore (RUSTORE_BUILD=true) : 3 чистые вкладки «Чаты», «ИИ-Напарник», «Настройки» — БЕЗ PRO и оплат;
     *  - Сайт  (RUSTORE_BUILD=false): 4 вкладки «Чаты», «ИИ-Напарник», «PRO», «Настройки».
     *
     * Фирменный Splash: логотип «АльтСвязь» на светлом фоне с плавным AlphaAnimation.
     * Нижняя навигация — векторные иконки (Canvas Drawables) с овальной подсветкой активной вкладки.
     *
 * Единый линейный поток UI: весь контент живёт внутри вертикального {@code LinearLayout root},
 * где контент (contentContainer, вес 1f) идёт ПЕРВЫМ, а нижняя навигация — ВТОРОЙ фиксированной
 * высотой 60dp. Возрастной гейт и онбординг вставляются прямо в contentContainer (при скрытой
 * нижней панели), а не поверх как отдельный оверлей, поэтому касания никогда не блокируются.
 * Никаких «тихих» пустых catch при построении панелей: любая ошибка показывается её точным
 * стеком (Log.getStackTraceString) красным прямо в contentContainer.
 */
public class MainActivity extends Activity {

    private final List<BasePanel> panels = new ArrayList<>();
    private final List<LinearLayout> tabCells = new ArrayList<>();
    private final List<IconView> tabIcons = new ArrayList<>();
    private final List<TextView> tabLabels = new ArrayList<>();
    private FrameLayout contentContainer;
    private LinearLayout bottomBar;
    private int current = 0;

    private String userKey;
    private String deviceFp;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        try {
            userKey = Prefs.userKey(this);
            deviceFp = Prefs.deviceFp(this);

            // Фирменный Splash c AlphaAnimation (0,4 c), затем линейный поток UI.
            showSplash();
        } catch (Throwable t) {
            showFatalDialog(Log.getStackTraceString(t));
        }
    }

    /** Аккуратный диалог с текстом ошибки вместо закрытия на рабочий стол. */
    private void showFatalDialog(String msg) {
        try {
            new android.app.AlertDialog.Builder(this)
                    .setTitle("⚠️ Произошла ошибка")
                    .setMessage(msg == null || msg.isEmpty() ? "Неизвестная ошибка. Попробуйте перезапустить приложение." : msg)
                    .setCancelable(false)
                    .setPositiveButton("Продолжить", (d, w) -> {
                        try { ensureRoot(); } catch (Throwable ignored2) { /* не критично */ }
                    })
                    .setNegativeButton("Закрыть", (d, w) -> finishAffinity())
                    .show();
        } catch (Throwable ignored) {
            // диалог не показать — завершаем мягко
        }
    }

    private void showSplash() {
        FrameLayout splash = new FrameLayout(this);
        splash.setBackgroundColor(Ui.BG_DEEP);

        // «Логотип»: фирменная сфера + название АльтСвязь по центру.
        LinearLayout logoBox = new LinearLayout(this);
        logoBox.setOrientation(LinearLayout.VERTICAL);
        logoBox.setGravity(Gravity.CENTER);

        IconView icon = new IconView(this, IconView.AI, 64);
        icon.setColor(Ui.SAPPHIRE);
        logoBox.addView(icon);

        TextView name = new TextView(this);
        name.setText("АльтСвязь");
        name.setTextSize(30);
        name.setTextColor(Ui.TEXT1);
        name.setTypeface(Typeface.DEFAULT_BOLD);
        name.setGravity(Gravity.CENTER);
        name.setPadding(Ui.dp(this, 0), Ui.dp(this, 16), Ui.dp(this, 0), 0);
        logoBox.addView(name);

        TextView sub = new TextView(this);
        sub.setText("настоящий мессенджер с ИИ");
        sub.setTextSize(14);
        sub.setTextColor(Ui.TEXT2);
        sub.setGravity(Gravity.CENTER);
        sub.setPadding(Ui.dp(this, 0), Ui.dp(this, 6), Ui.dp(this, 0), 0);
        logoBox.addView(sub);

        splash.addView(logoBox, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        setContentView(splash);

        AlphaAnimation in = new AlphaAnimation(0f, 1f);
        in.setDuration(400);
        in.setFillAfter(true);
        logoBox.startAnimation(in);

        logoBox.postDelayed(() -> runOnUiThread(() -> {
            // плавный уход сплэша
            AlphaAnimation out = new AlphaAnimation(1f, 0f);
            out.setDuration(250);
            out.setFillAfter(true);
            out.setAnimationListener(new Animation.AnimationListener() {
                @Override public void onAnimationStart(Animation a) { }
                @Override public void onAnimationRepeat(Animation a) { }
                @Override public void onAnimationEnd(Animation a) {
                    nextAfterSplash();
                }
            });
            splash.startAnimation(out);
        }), 400);
    }

    /**
     * Единый корневой макет: вертикальный LinearLayout (контент вес 1f + нижняя навигация 60dp).
     * Строится один раз и переиспользуется всеми состояниями интерфейса.
     */
    private void ensureRoot() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Ui.BG);
        root.setLayoutParams(new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        root.setFitsSystemWindows(true);

        // Контент — ПЕРВЫМ в вертикальном контейнере, занимает всё свободное место (вес 1f).
        contentContainer = new FrameLayout(this);
        LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f);
        root.addView(contentContainer, clp);

        // Нижняя навигация — ВТОРОЙ, фиксированная высота 60dp.
        bottomBar = buildBottomBar();
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(60));
        root.addView(bottomBar, blp);

        setContentView(root);
    }

    /**
     * Показывает одну панель внутри contentContainer. {@code showBottom} управляет видимостью
     * нижней навигации (для AgeGate/Onboarding она скрыта, для основных вкладок — видна).
     */
    private void showInContainer(View v, boolean showBottom) {
        if (contentContainer == null) return;
        contentContainer.setVisibility(View.VISIBLE);
        contentContainer.removeAllViews();
        v.setVisibility(View.VISIBLE);
        contentContainer.addView(v, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        if (bottomBar != null) {
            bottomBar.setVisibility(showBottom ? View.VISIBLE : View.GONE);
        }
    }

    /** Красное сообщение ошибки прямо в contentContainer, чтобы экран никогда не был пустым. */
    private void showErrorInContainer(Throwable t) {
        String text = (t == null) ? "Неизвестная ошибка" : Log.getStackTraceString(t);
        try {
            ensureRoot();
            TextView err = new TextView(this);
            err.setText(text);
            err.setTextSize(14);
            err.setTextColor(0xFFDC2626);
            err.setGravity(Gravity.CENTER_VERTICAL | Gravity.START);
            err.setPadding(dp(20), dp(40), dp(20), dp(20));
            showInContainer(err, false);
        } catch (Throwable ignored) {
            showFatalDialog(text);
        }
    }

    private void nextAfterSplash() {
        route();
    }

    /**
     * Единый линейный поток интерфейса:
     *  1) возраст 16+ не подтверждён      → AgeGatePanel внутри contentContainer (bottomNav скрыт);
     *  2) иначе пользователь не авторизован (session_token пуст) → OnboardingPanel (bottomNav скрыт);
     *  3) иначе                            → нижняя навигация + showTab(0).
     * Любая ошибка построения выводится красным в contentContainer — молча пустого экрана нет.
     */
    private void route() {
        try {
            ensureRoot();

            if (!Prefs.ageOk(this)) {
                AgeGatePanel agePanel = new AgeGatePanel(this, () -> {
                    Prefs.setAgeOk(MainActivity.this, true);
                    route();
                });
                showInContainer(agePanel.getView(), false);
                return;
            }

            // Авторизация определяется по session_token: пустой токен — значит не вошли.
            boolean authed = !Prefs.sessionToken(this).isEmpty();
            if (!authed) {
                OnboardingPanel onboard = new OnboardingPanel(this, () -> {
                    Prefs.setOnboarded(MainActivity.this, true);
                    route();
                });
                showInContainer(onboard.getView(), false);
                return;
            }

            showMain();
        } catch (Throwable t) {
            showErrorInContainer(t);
        }
    }

    private void showMain() {
        try {
            ensureRoot();
            buildPanels(contentContainer);
            if (bottomBar != null) bottomBar.setVisibility(View.VISIBLE);
            showTab(0);
        } catch (Throwable t) {
            showErrorInContainer(t);
        }
    }

    /** Выход из аккаунта: очистка сессии и возврат на экран входа. */
    public void logoutAndShowLogin() {
        try {
            runOnUiThread(() -> {
                Prefs.setSessionToken(MainActivity.this, "");
                Prefs.setUsername(MainActivity.this, "");
                Prefs.setDisplayName(MainActivity.this, "");
                Prefs.setEmail(MainActivity.this, "");
                Prefs.setProfileIsPro(MainActivity.this, false);
                Prefs.setAuthVerified(MainActivity.this, false);
                Prefs.setOnboarded(MainActivity.this, false);
                current = 0;
                panels.clear();
                route();
            });
        } catch (Throwable t) {
            // даже при сбое принудительно возвращаем на экран входа
            Prefs.setOnboarded(MainActivity.this, false);
            try { route(); } catch (Throwable ignored) { }
        }
    }

    private void buildPanels(FrameLayout content) {
        panels.clear();

        // 1. Чаты (всегда). Двухэкранная архитектура: при открытии полноэкранной
        // переписки (Экран 2) прячем нижнюю панель вкладок, при возврате — показываем.
        ChatsPanel chats = new ChatsPanel(this, userKey, deviceFp);
        chats.setOnChatVisibilityChanged(showBottom -> {
            if (bottomBar != null) bottomBar.setVisibility(showBottom ? View.VISIBLE : View.GONE);
        });
        panels.add(chats);

        // 2. ИИ-Напарник (всегда)
        panels.add(new AIPanel(this, userKey, deviceFp));

        // 3. PRO — ТОЛЬКО в версии с сайта (RUSTORE_BUILD=false)
        if (!Config.RUSTORE_BUILD) {
            panels.add(new ProPanel(this, userKey, deviceFp));
        }

        // последняя: Настройки (всегда)
        panels.add(new SettingsPanel(this, userKey, deviceFp));

        for (BasePanel p : panels) {
            View v = p.getView();
            v.setVisibility(View.GONE);
            contentContainer.addView(v, new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.MATCH_PARENT));
        }
        // Принудительное обновление сразу после создания аккаунта:
        // шапка профиля (имя, @username, инициалы) и список чатов/людей с сервера.
        for (BasePanel p : panels) {
            if (p instanceof SettingsPanel) ((SettingsPanel) p).refreshProfileUi();
            if (p instanceof ChatsPanel) ((ChatsPanel) p).refreshFromServer();
        }
    }

    private LinearLayout buildBottomBar() {
        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setBackgroundColor(Ui.SURF);

        // Метки строго по строению вкладок
        String[] labels = Config.RUSTORE_BUILD
                ? new String[]{"Чаты", "ИИ-Напарник", "Настройки"}
                : new String[]{"Чаты", "ИИ-Напарник", "PRO", "Настройки"};
        int[] iconTypes = Config.RUSTORE_BUILD
                ? new int[]{IconView.CHAT, IconView.AI, IconView.SETTINGS}
                : new int[]{IconView.CHAT, IconView.AI, IconView.CROWN, IconView.SETTINGS};

        for (int i = 0; i < labels.length; i++) {
            final int idx = i;

            // Ячейка: иконка + подпись, овальная подсветка активной
            LinearLayout cell = new LinearLayout(this);
            cell.setOrientation(LinearLayout.VERTICAL);
            cell.setGravity(Gravity.CENTER);
            cell.setLayoutParams(new LinearLayout.LayoutParams(0,
                    ViewGroup.LayoutParams.MATCH_PARENT, 1f));

            IconView iv = new IconView(this, iconTypes[i], 24);
            iv.setLayoutParams(new ViewGroup.LayoutParams(Ui.dp(this, 28), Ui.dp(this, 28)));
            cell.addView(iv);

            TextView tv = new TextView(this);
            tv.setText(labels[i]);
            tv.setTextSize(11);
            tv.setTextColor(Ui.TEXT2);
            tv.setGravity(Gravity.CENTER);
            tv.setIncludeFontPadding(false);
            cell.addView(tv);

            cell.setOnClickListener(v -> showTab(idx));
            bar.addView(cell);
            tabIcons.add(iv);
            tabLabels.add(tv);
            tabCells.add(cell);
        }
        return bar;
    }

    private void showTab(int idx) {
        current = idx;
        if (panels.size() == 0 || contentContainer == null) {
            return;
        }
        if (idx < 0 || idx >= panels.size()) {
            idx = 0;
            current = 0;
        }

        // Гарантированный показ одной панели: контейнер очищается и получает
        // только выбранную вкладку с MATCH_PARENT по ширине и высоте.
        BasePanel panel = panels.get(idx);
        contentContainer.setVisibility(View.VISIBLE);
        contentContainer.removeAllViews();
        panel.getView().setVisibility(View.VISIBLE);
        contentContainer.addView(panel.getView(), new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT));

        for (int i = 0; i < tabIcons.size(); i++) {
            boolean active = (i == idx);
            tabIcons.get(i).setColor(active ? Ui.GOLD : Ui.TEXT2);
            tabLabels.get(i).setTextColor(active ? Ui.GOLD : Ui.TEXT2);
            tabCells.get(i).setBackground(active
                    ? Ui.round(this, 0x142563EB, 18)
                    : null);
        }
        if (idx < panels.size() && panels.get(idx) instanceof AIPanel) {
            ((AIPanel) panels.get(idx)).onResume();
        }
        if (idx < panels.size() && panels.get(idx) instanceof SettingsPanel) {
            ((SettingsPanel) panels.get(idx)).onResume();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (panels.size() > 0 && panels.get(0) instanceof ChatsPanel) {
            ((ChatsPanel) panels.get(0)).sendPing();
        }
    }

    @Override
    protected void onStop() {
        super.onStop();
        if (panels.size() > 0 && panels.get(0) instanceof ChatsPanel) {
            ((ChatsPanel) panels.get(0)).sendOfflinePing();
        }
    }


    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, android.content.Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == 1001 && panels.size() > 1 && panels.get(1) instanceof AIPanel) {
            ((AIPanel) panels.get(1)).onVoiceResult(resultCode, data);
        } else if (requestCode == 1002 && panels.size() > 0 && panels.get(0) instanceof ChatsPanel) {
            ((ChatsPanel) panels.get(0)).onVoiceResult(resultCode, data);
        } else if (requestCode == 2001) {
            // Фото-аватар из галереи → Настройки.
            boolean found = false;
            for (BasePanel p : panels) {
                if (p instanceof SettingsPanel) { ((SettingsPanel) p).onAvatarResult(resultCode, data); found = true; break; }
            }
            if (!found && panels.size() > 0 && panels.get(panels.size() - 1) instanceof SettingsPanel) {
                ((SettingsPanel) panels.get(panels.size() - 1)).onAvatarResult(resultCode, data);
            }
        }
    }

    @Override
    public void onBackPressed() {
        // Если открыта полноэкранная переписка (Экран 2) — плавно возвращаем в список чатов.
        if (current == 0 && panels.size() > 0 && panels.get(0) instanceof ChatsPanel
                && ((ChatsPanel) panels.get(0)).isChatOpen()) {
            ((ChatsPanel) panels.get(0)).closeChat();
            return;
        }
        if (current != 0) {
            showTab(0);
        } else {
            moveTaskToBack(true);
        }
    }
}

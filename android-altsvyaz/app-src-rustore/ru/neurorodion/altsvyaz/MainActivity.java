package ru.neurorodion.altsvyaz;

import android.app.Activity;
import android.content.Context;
import android.graphics.Typeface;
import android.os.Bundle;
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
 * Главная активность «АльтСвязь» (сборка для RuStore).
 *
 * В этой версии всего 3 чистые вкладки: «Чаты», «ИИ-Напарник», «Настройки».
 * Нет ни вкладки, ни упоминаний платных подписок или оплат.
 *
 * Фирменный Splash: логотип и название «АльтСвязь» на тёмно-сапфировом фоне
 * с плавным AlphaAnimation (0,4 с). Нижняя навигация — векторные иконки
 * с овальной подсветкой активной вкладки.
 */
public class MainActivity extends Activity {

    private final List<BasePanel> panels = new ArrayList<>();
    private final List<LinearLayout> tabCells = new ArrayList<>();
    private final List<IconView> tabIcons = new ArrayList<>();
    private final List<TextView> tabLabels = new ArrayList<>();
    private int current = 0;

    private String userKey;
    private String deviceFp;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        userKey = Prefs.userKey(this);
        deviceFp = Prefs.deviceFp(this);
        showSplash();
    }

    private void showSplash() {
        FrameLayout splash = new FrameLayout(this);
        splash.setBackgroundColor(Ui.BG_DEEP);

        LinearLayout logoBox = new LinearLayout(this);
        logoBox.setOrientation(LinearLayout.VERTICAL);
        logoBox.setGravity(Gravity.CENTER);

        IconView icon = new IconView(this, IconView.AI, 64);
        icon.setColor(Ui.GOLD);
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
            AlphaAnimation out = new AlphaAnimation(1f, 0f);
            out.setDuration(250);
            out.setFillAfter(true);
            out.setAnimationListener(new Animation.AnimationListener() {
                @Override public void onAnimationStart(Animation a) { }
                @Override public void onAnimationRepeat(Animation a) { }
                @Override public void onAnimationEnd(Animation a) { nextAfterSplash(); }
            });
            splash.startAnimation(out);
        }), 400);
    }

    private void nextAfterSplash() {
        if (!Prefs.ageOk(this)) {
            setContentView(new AgeGatePanel(this, () -> {
                Prefs.setAgeOk(MainActivity.this, true);
                afterAgeGate();
            }).getView());
            return;
        }
        afterAgeGate();
    }

    private void afterAgeGate() {
        if (!Prefs.onboarded(this)) {
            launchOnboarding();
            return;
        }
        buildMain();
    }

    private void launchOnboarding() {
        setContentView(new OnboardingPanel(this, () -> {
            Prefs.setOnboarded(MainActivity.this, true);
            buildMain();
        }).getView());
    }

    private void buildMain() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Ui.BG);
        root.setLayoutParams(new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        root.setFitsSystemWindows(true);

        FrameLayout content = new FrameLayout(this);
        LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f);
        root.addView(content, clp);

        LinearLayout bottomBar = buildBottomBar();
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(this, 62));
        root.addView(bottomBar, blp);

        setContentView(root);

        // 3 вкладки: Чаты, ИИ-Напарник, Настройки (без PRO/оплат)
        panels.add(new ChatsPanel(this, userKey, deviceFp));
        panels.add(new AIPanel(this, userKey, deviceFp));
        panels.add(new SettingsPanel(this, userKey, deviceFp));

        for (BasePanel p : panels) {
            content.addView(p.getView(), new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        }
        // Принудительное обновление сразу после создания аккаунта:
        // шапка профиля (имя, @username, инициалы) и список чатов/людей с сервера.
        for (BasePanel p : panels) {
            if (p instanceof SettingsPanel) ((SettingsPanel) p).refreshProfileUi();
            if (p instanceof ChatsPanel) ((ChatsPanel) p).refreshFromServer();
        }
        showTab(0);
    }

    private LinearLayout buildBottomBar() {
        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setBackgroundColor(Ui.SURF);
        bar.setElevation(Ui.dp(this, 10));

        String[] labels = {"Чаты", "ИИ-Напарник", "Настройки"};
        int[] iconTypes = {IconView.CHAT, IconView.AI, IconView.SETTINGS};

        for (int i = 0; i < labels.length; i++) {
            final int idx = i;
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
        for (int i = 0; i < panels.size(); i++) {
            panels.get(i).getView().setVisibility(i == idx ? View.VISIBLE : View.GONE);
        }
        for (int i = 0; i < tabIcons.size(); i++) {
            boolean active = (i == idx);
            tabIcons.get(i).setColor(active ? Ui.GOLD : Ui.TEXT2);
            tabLabels.get(i).setTextColor(active ? Ui.GOLD : Ui.TEXT2);
            tabCells.get(i).setBackground(active ? Ui.round(this, 0x1AFBBF24, 18) : null);
        }
        if (idx < panels.size() && panels.get(idx) instanceof AIPanel) {
            ((AIPanel) panels.get(idx)).onResume();
        }
        if (idx < panels.size() && panels.get(idx) instanceof SettingsPanel) {
            ((SettingsPanel) panels.get(idx)).onResume();
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, android.content.Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == 1001 && panels.size() > 1 && panels.get(1) instanceof AIPanel) {
            ((AIPanel) panels.get(1)).onVoiceResult(resultCode, data);
        } else if (requestCode == 1002 && panels.size() > 0 && panels.get(0) instanceof ChatsPanel) {
            ((ChatsPanel) panels.get(0)).onVoiceResult(resultCode, data);
        }
    }

    @Override
    public void onBackPressed() {
        if (current != 0) {
            showTab(0);
        } else {
            moveTaskToBack(true);
        }
    }
}
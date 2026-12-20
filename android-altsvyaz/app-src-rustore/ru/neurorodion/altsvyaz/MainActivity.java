package ru.neurorodion.altsvyaz;

import android.app.Activity;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.List;

/**
 * Главная активность АльтСвязь: нативная нижняя панель из 4 вкладок
 * (Чаты, ИИ-Напарник, PRO, Профиль) и переключение экранов без WebView.
 */
public class MainActivity extends Activity {

    private final List<BasePanel> panels = new ArrayList<>();
    private final List<TextView> tabs = new ArrayList<>();
    private int current = 0;

    private String userKey;
    private String deviceFp;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        userKey = Prefs.userKey(this);
        deviceFp = Prefs.deviceFp(this);

        // Экран подтверждения возраста 16+ (требование модерации RuStore).
        if (!Prefs.ageOk(this)) {
            setContentView(new AgeGatePanel(this, () -> {
                Prefs.setAgeOk(MainActivity.this, true);
                nextAfterAgeGate();
            }).getView());
            return;
        }

        nextAfterAgeGate();
    }

    private void nextAfterAgeGate() {
        // Первый вход: экран выбора @username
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
        root.setBackgroundColor(0xFF0B1220);
        root.setFitsSystemWindows(true);
        root.setLayoutParams(new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        // Контент
        FrameLayout content = new FrameLayout(this);
        LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f);
        root.addView(content, clp);

        // Нижняя нативная панель вкладок
        LinearLayout bottomBar = buildBottomBar();
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(58));
        root.addView(bottomBar, blp);

        setContentView(root);

        panels.add(new ChatsPanel(this, userKey, deviceFp));
        panels.add(new AIPanel(this, userKey, deviceFp));
        panels.add(new ProPanel(this, userKey, deviceFp));
        panels.add(new ProfilePanel(this, userKey, deviceFp));

        for (BasePanel p : panels) {
            content.addView(p.getView(), new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        }
        showTab(0);
    }

    private LinearLayout buildBottomBar() {
        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setBackgroundColor(0xFF0E1730);
        bar.setElevation(dp(8));

        String[] labels = {"💬 Чат", "✨ ИИ", "👑 PRO", "👤 Я"};
        for (int i = 0; i < labels.length; i++) {
            final int idx = i;
            TextView tv = new TextView(this);
            tv.setText(labels[i]);
            tv.setGravity(android.view.Gravity.CENTER);
            tv.setTextSize(12);
            tv.setTextColor(0xFF94A3B8);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0,
                    ViewGroup.LayoutParams.MATCH_PARENT, 1f);
            bar.addView(tv, lp);
            tv.setOnClickListener(v -> showTab(idx));
            tabs.add(tv);
        }
        return bar;
    }

    private void showTab(int idx) {
        current = idx;
        for (int i = 0; i < panels.size(); i++) {
            panels.get(i).getView().setVisibility(i == idx ? View.VISIBLE : View.GONE);
        }
        for (int i = 0; i < tabs.size(); i++) {
            tabs.get(i).setTextColor(i == idx ? 0xFFFBBF24 : 0xFF94A3B8);
        }
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, android.content.Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == 1001 && !panels.isEmpty() && panels.get(1) instanceof AIPanel) {
            ((AIPanel) panels.get(1)).onVoiceResult(resultCode, data);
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
package ru.neurorodion.altsvyaz;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.graphics.Typeface;
import android.speech.RecognizerIntent;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/**
 * Вкладка «ИИ-Напарник» (карточки быстрых промптов): горизонтальная карусель
 * скруглённых карточек-подсказок + чат с ИИ и голосовым вводом (RecognizerIntent).
 */
public class AIPanel extends BasePanel {

    private static final int REQ_VOICE = 1001;

    private final Context appCtx;
    private final Activity activity;
    private final String userKey;
    private final String deviceFp;

    private LinearLayout historyArea;
    private ScrollView scroll;

    private static final String[][] QUICK = {
            {"📝", "Написать пост"},
            {"💡", "Идея для проекта"},
            {"🌐", "Перевод текста"},
            {"🗓", "План на день"},
            {"✍️", "Приветствие для канала"},
            {"🔍", "Объясни простыми словами"}
    };

    public AIPanel(Context context, String userKey, String deviceFp) {
        super(context);
        this.appCtx = context;
        this.activity = (Activity) context;
        this.userKey = userKey;
        this.deviceFp = deviceFp;
        build();
    }

    private void build() {
        root.removeAllViews();
        root.setBackgroundColor(Ui.BG);
        root.addView(Ui.h1(ctx, "ИИ-Напарник"));
        TextView sub = new TextView(ctx);
        sub.setText("Карманный ИИ: спросите или используйте голосовой ввод.");
        sub.setTextSize(13);
        sub.setTextColor(Ui.TEXT2);
        sub.setPadding(Ui.dp(ctx,18), 0, Ui.dp(ctx,18), Ui.dp(ctx,4));
        root.addView(sub);

        // Горизонтальная карусель карточек-подсказок
        HorizontalScrollView carousel = new HorizontalScrollView(ctx);
        carousel.setHorizontalScrollBarEnabled(false);
        LinearLayout chipRow = new LinearLayout(ctx);
        chipRow.setOrientation(LinearLayout.HORIZONTAL);
        chipRow.setPadding(Ui.dp(ctx,18), Ui.dp(ctx,6), Ui.dp(ctx,18), Ui.dp(ctx,6));
        for (String[] q : QUICK) {
            chipRow.addView(quickCard(q[0], q[1]));
        }
        carousel.addView(chipRow, new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT));
        root.addView(carousel);

        // История (скролл)
        scroll = new ScrollView(ctx);
        scroll.setFillViewport(true);
        historyArea = new LinearLayout(ctx);
        historyArea.setOrientation(LinearLayout.VERTICAL);
        historyArea.setPadding(Ui.dp(ctx,14), Ui.dp(ctx,6), Ui.dp(ctx,14), Ui.dp(ctx,6));
        scroll.addView(historyArea, new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT));
        root.addView(scroll, params(1f));

        addHistory("АльтСвязь ИИ", "Привет! Я ваш ИИ-напарник. Задайте вопрос или нажмите 🎤.", false);

        // Ввод + микрофон + отправить
        LinearLayout rowIn = Ui.row(ctx);
        rowIn.setPadding(Ui.dp(ctx,14), Ui.dp(ctx,6), Ui.dp(ctx,14), Ui.dp(ctx,10));
        final EditText input = Ui.edit(ctx, "Задайте вопрос ИИ…", 24);
        rowIn.addView(input, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        TextView mic = roundBtn("🎤", () -> startVoice());
        rowIn.addView(mic, roundLp());
        TextView send = roundBtn("➤", () -> {
            String t = input.getText().toString().trim();
            input.setText("");
            if (!t.isEmpty()) send(t, false);
        });
        rowIn.addView(send, roundLp());

        root.addView(rowIn);
    }

    private View quickCard(String emoji, String label) {
        LinearLayout card = Ui.col(ctx);
        card.setGravity(Gravity.CENTER);
        card.setBackground(Ui.roundGradient(ctx, Ui.SURF2, Ui.SURF3, 18));
        card.setElevation(Ui.dp(ctx,1));
        int w = Ui.dp(ctx, 108);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(w, Ui.dp(ctx,86));
        lp.setMargins(Ui.dp(ctx,4), Ui.dp(ctx,4), Ui.dp(ctx,4), Ui.dp(ctx,4));
        card.setLayoutParams(lp);

        TextView em = new TextView(ctx);
        em.setText(emoji);
        em.setTextSize(24);
        em.setGravity(Gravity.CENTER);
        card.addView(em);

        TextView lb = new TextView(ctx);
        lb.setText(label);
        lb.setTextSize(12.5f);
        lb.setTextColor(Ui.TEXT1);
        lb.setTypeface(Typeface.DEFAULT_BOLD);
        lb.setGravity(Gravity.CENTER);
        lb.setPadding(Ui.dp(ctx,4), Ui.dp(ctx,4), Ui.dp(ctx,4), Ui.dp(ctx,4));
        card.addView(lb);

        card.setOnClickListener(v -> send(label + ":", true));
        return card;
    }

    private TextView roundBtn(String label, Runnable onTap) {
        TextView b = new TextView(ctx);
        b.setText(label);
        b.setTextSize(17);
        b.setTextColor(Ui.INK);
        b.setGravity(Gravity.CENTER);
        b.setBackground(Ui.round(ctx, Ui.SAPPHIRE, 999));
        b.setLayoutParams(new LinearLayout.LayoutParams(Ui.dp(ctx,44), Ui.dp(ctx,44)));
        b.setOnClickListener(v -> onTap.run());
        return b;
    }

    private LinearLayout.LayoutParams roundLp() {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(Ui.dp(ctx,44), Ui.dp(ctx,44));
        lp.setMargins(Ui.dp(ctx,8), 0, 0, 0);
        return lp;
    }

    private void addHistory(String who, String text, boolean mine) {
        LinearLayout msg = Ui.col(ctx);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, Ui.dp(ctx,6), 0, Ui.dp(ctx,6));
        msg.setLayoutParams(lp);
        msg.setBackground(mine ? Ui.round(ctx, Ui.BUBBLE_OUT, 18)
                                : Ui.round(ctx, Ui.BUBBLE_IN, 18));
        if (!mine) msg.setElevation(Ui.dp(ctx,1));
        msg.setGravity(mine ? Gravity.RIGHT : Gravity.LEFT);

        TextView whoTv = new TextView(ctx);
        whoTv.setText(who);
        whoTv.setTextSize(11.5f);
        whoTv.setTextColor(mine ? 0xBFE6F1FF : Ui.TEXT2);
        whoTv.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,6), Ui.dp(ctx,12), 0);
        msg.addView(whoTv);

        TextView body = new TextView(ctx);
        body.setText(text);
        body.setTextSize(14);
        body.setTextColor(mine ? Ui.WHITE : Ui.TEXT1);
        body.setPadding(Ui.dp(ctx,12), Ui.dp(ctx,2), Ui.dp(ctx,12), Ui.dp(ctx,8));
        msg.addView(body);

        historyArea.addView(msg);
        scroll.post(() -> scroll.fullScroll(ScrollView.FOCUS_DOWN));
    }

    private void send(final String text, boolean fromChip) {
        addHistory("Ты", text, true);
        Net.post(appCtx, "/api/chat", Json.makeBody2("message", text.trim(), "model", "gigachat"), (o, ok) -> {
            if (ok) {
                String reply = Json.safeGet(o, "reply");
                addHistory("АльтСвязь ИИ", reply.isEmpty() ? "(пустой ответ)" : reply, false);
            } else {
                addHistory("АльтСвязь ИИ", "Ошибка: " + Json.safeGet(o, "error"), false);
            }
        });
    }

    private void startVoice() {
        try {
            Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "ru-RU");
            intent.putExtra(RecognizerIntent.EXTRA_PROMPT, "Скажите сообщение для ИИ");
            activity.startActivityForResult(intent, REQ_VOICE);
        } catch (Exception e) {
            Toast.makeText(appCtx, "Голосовой ввод недоступен на этом устройстве", Toast.LENGTH_LONG).show();
        }
    }

    /** Вызывается MainActivity.onActivityResult при возврате голосового ввода. */
    public void onVoiceResult(int resultCode, Intent data) {
        if (resultCode == Activity.RESULT_OK && data != null) {
            ArrayList<String> matches = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
            if (matches != null && !matches.isEmpty()) {
                send(matches.get(0), false);
                return;
            }
        }
        Toast.makeText(appCtx, "Речь не распознана", Toast.LENGTH_SHORT).show();
    }

    public void onResume() { /* пригодится для авто-обновления */ }
}
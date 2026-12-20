package ru.neurorodion.altsvyaz;

import android.content.Context;
import android.graphics.Typeface;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * База панелей вкладок: вертикальный линейный контейнер и набор хелперов.
 */
public abstract class BasePanel {
    protected final Context ctx;
    protected final LinearLayout root;
    protected final int W = ViewGroup.LayoutParams.MATCH_PARENT;
    protected final int H = ViewGroup.LayoutParams.WRAP_CONTENT;

    public BasePanel(Context context) {
        this.ctx = context;
        this.root = new LinearLayout(context);
        this.root.setOrientation(LinearLayout.VERTICAL);
        this.root.setBackgroundColor(0xFF0B1220);
    }

    public View getView() { return root; }

    protected int dp(int v) {
        return Math.round(v * ctx.getResources().getDisplayMetrics().density);
    }

    protected LinearLayout.LayoutParams params(float weight) {
        return new LinearLayout.LayoutParams(W, 0, weight);
    }

    protected LinearLayout.LayoutParams wrap() {
        return new LinearLayout.LayoutParams(W, H);
    }

    protected TextView text(String s, float sp, int color, boolean bold) {
        TextView tv = new TextView(ctx);
        tv.setText(s);
        tv.setTextSize(sp);
        tv.setTextColor(color);
        if (bold) tv.setTypeface(Typeface.DEFAULT_BOLD);
        tv.setPadding(dp(20), dp(8), dp(20), dp(8));
        return tv;
    }

    protected TextView button(String label, Runnable onTap) {
        TextView b = new TextView(ctx);
        b.setText(label);
        b.setTextSize(15);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setTextColor(0xFF0B1220);
        b.setGravity(17);
        b.setBackgroundColor(0xFFFBBF24);
        b.setPadding(dp(16), dp(14), dp(16), dp(14));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(W, H);
        lp.setMargins(dp(20), dp(10), dp(20), dp(10));
        b.setLayoutParams(lp);
        if (onTap != null) b.setOnClickListener(v -> onTap.run());
        return b;
    }
}
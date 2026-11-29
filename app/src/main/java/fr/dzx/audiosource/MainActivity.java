package fr.dzx.audiosource;

import android.Manifest;
import android.app.Activity;
import android.content.ComponentName;
import android.content.Intent;
import android.content.ServiceConnection;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.IBinder;
import android.provider.Settings;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.MenuItem;
import android.view.View;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.PopupMenu;
import android.widget.ScrollView;

import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;

import com.google.android.material.button.MaterialButton;
import com.google.android.material.card.MaterialCardView;
import com.google.android.material.dialog.MaterialAlertDialogBuilder;
import com.google.android.material.textview.MaterialTextView;

public class MainActivity extends Activity {
    private static final int REQUEST_PERMISSIONS = 7;
    /** Extra used by the host monitor/installer to start recording without a tap. */
    static final String EXTRA_START = "start";

    private MaterialTextView statusView;
    private MaterialTextView permissionView;
    private MaterialCardView permissionCard;
    private MaterialButton btnToggle;
    private RecordService service;
    private boolean bound;
    private boolean startAfterPermission;
    private boolean running;

    private final ServiceConnection serviceConnection = new ServiceConnection() {
        @Override
        public void onServiceConnected(ComponentName name, IBinder binder) {
            service = ((RecordService.LocalBinder) binder).getService();
            service.setStateListener(state -> runOnUiThread(() -> showState(state)));
            bound = true;
            showState(service.getState());
        }

        @Override
        public void onServiceDisconnected(ComponentName name) {
            bound = false;
            service = null;
            showState(RecordService.State.STOPPED);
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        buildScreen();
        updatePermissions();
        if (hasMicrophonePermission()) {
            bindService(new Intent(this, RecordService.class), serviceConnection, BIND_AUTO_CREATE);
        }
        startIfRequested(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        startIfRequested(intent);
    }

    /**
     * The service is not exported, so the Linux host launches this activity
     * with {@code --ez start true} to start recording after it force-stops
     * the app (auto-reconnect). Starting an exported activity is allowed
     * from adb; starting the private service directly is not.
     */
    private void startIfRequested(Intent intent) {
        boolean requested = intent != null && intent.getBooleanExtra(EXTRA_START, false);
        if (wantsStart(requested, hasMicrophonePermission())) {
            RecordService.start(this);
        }
    }

    static boolean wantsStart(boolean startRequested, boolean microphoneGranted) {
        return startRequested && microphoneGranted;
    }

    @Override
    protected void onDestroy() {
        if (bound) {
            service.setStateListener(null);
            unbindService(serviceConnection);
            bound = false;
        }
        super.onDestroy();
    }

    // ------------------------------------------------------------------
    // UI (Material 3, built programmatically to match the project style)
    // ------------------------------------------------------------------
    private void buildScreen() {
        int pad = dp(16);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(pad, pad, pad, pad);

        // Header: title + overflow menu.
        LinearLayout header = new LinearLayout(this);
        header.setOrientation(LinearLayout.HORIZONTAL);
        header.setGravity(Gravity.CENTER_VERTICAL);
        MaterialTextView title = new MaterialTextView(this);
        title.setText(R.string.app_name);
        title.setTextSize(28);
        title.setTypeface(null, android.graphics.Typeface.BOLD);
        header.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        MaterialButton overflow = new MaterialButton(this);
        overflow.setText("\u22EE");
        overflow.setContentDescription(getString(R.string.action_about));
        overflow.setOnClickListener(v -> showOverflow(v));
        header.addView(overflow);
        root.addView(header, spaced());

        // Status card (icon + state), always visible.
        MaterialCardView statusCard = new MaterialCardView(this);
        LinearLayout statusRow = new LinearLayout(this);
        statusRow.setOrientation(LinearLayout.HORIZONTAL);
        statusRow.setGravity(Gravity.CENTER_VERTICAL);
        int cardPad = dp(16);
        statusRow.setPadding(cardPad, cardPad, cardPad, cardPad);
        ImageView icon = new ImageView(this);
        icon.setImageResource(R.drawable.ic_microphone);
        LinearLayout.LayoutParams iconLp =
                new LinearLayout.LayoutParams(dp(48), dp(48));
        iconLp.setMargins(0, 0, dp(16), 0);
        icon.setLayoutParams(iconLp);
        statusRow.addView(icon);
        statusView = new MaterialTextView(this);
        statusView.setTextSize(19);
        statusView.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        statusRow.addView(statusView);
        statusCard.addView(statusRow);
        root.addView(statusCard, spaced());

        // Permission card: shown only while microphone access is missing.
        permissionCard = new MaterialCardView(this);
        LinearLayout permCol = new LinearLayout(this);
        permCol.setOrientation(LinearLayout.VERTICAL);
        permCol.setPadding(cardPad, cardPad, cardPad, cardPad);
        permissionView = new MaterialTextView(this);
        permissionView.setTextSize(14);
        permCol.addView(permissionView);
        MaterialButton review = new MaterialButton(this);
        review.setText(R.string.action_permissions);
        review.setOnClickListener(v -> requestMissingPermissions(false));
        permCol.addView(review, spaced());
        permissionCard.addView(permCol);
        permissionCard.setVisibility(View.GONE);
        root.addView(permissionCard, spaced());

        // Primary action: one Start/Stop toggle.
        btnToggle = new MaterialButton(this);
        btnToggle.setText(R.string.action_start);
        btnToggle.setLayoutParams(
                new LinearLayout.LayoutParams(-1, dp(56)));
        btnToggle.setOnClickListener(v -> onToggle());
        root.addView(btnToggle, spaced());

        // Connect-over-Wi-Fi (QR) section.
        root.addView(buildWirelessCard(cardPad), spaced());

        ScrollView scroll = new ScrollView(this);
        scroll.addView(root);
        setContentView(scroll);
    }

    private MaterialCardView buildWirelessCard(int cardPad) {
        MaterialCardView card = new MaterialCardView(this);
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(cardPad, cardPad, cardPad, cardPad);

        MaterialTextView title = new MaterialTextView(this);
        title.setText(R.string.wireless_qr_title);
        title.setTextSize(20);
        title.setTypeface(null, android.graphics.Typeface.BOLD);
        col.addView(title);

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            col.addView(step(R.string.wireless_qr_step1));
            col.addView(step(R.string.wireless_qr_step2));
            col.addView(step(R.string.wireless_qr_step3));
            MaterialButton open = new MaterialButton(this);
            open.setText(R.string.action_open_wireless_debug);
            open.setOnClickListener(v -> openWirelessDebugging());
            col.addView(open, spaced());
            MaterialTextView note = new MaterialTextView(this);
            note.setText(R.string.wireless_qr_note);
            note.setTextSize(13);
            col.addView(note, spaced());
        } else {
            col.addView(step(R.string.wireless_qr_usb_only));
        }
        card.addView(col);
        return card;
    }

    private MaterialTextView step(int textRes) {
        MaterialTextView view = new MaterialTextView(this);
        view.setText(textRes);
        view.setTextSize(15);
        return view;
    }

    private void showOverflow(View anchor) {
        PopupMenu menu = new PopupMenu(this, anchor);
        menu.getMenu().add(0, 1, 0, R.string.action_permissions);
        menu.getMenu().add(0, 2, 1, R.string.action_developer_options);
        menu.getMenu().add(0, 3, 2, R.string.action_about);
        menu.setOnMenuItemClickListener(this::onOverflowItem);
        menu.show();
    }

    private boolean onOverflowItem(MenuItem item) {
        switch (item.getItemId()) {
            case 1:
                requestMissingPermissions(false);
                return true;
            case 2:
                openDeveloperOptions();
                return true;
            case 3:
                showAbout();
                return true;
            default:
                return false;
        }
    }

    private void showAbout() {
        String version = getPackageManager() == null ? "" : versionName();
        new MaterialAlertDialogBuilder(this)
                .setTitle(R.string.app_name)
                .setMessage(getString(R.string.phone_intro)
                        + (TextUtils.isEmpty(version) ? "" : "\n\nVersion " + version))
                .setPositiveButton(android.R.string.ok, null)
                .show();
    }

    private String versionName() {
        try {
            return getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
        } catch (PackageManager.NameNotFoundException e) {
            return "";
        }
    }

    private void onToggle() {
        if (running) {
            RecordService.stop(this);
        } else {
            requestMissingPermissions(true);
        }
    }

    private int dp(int value) {
        return (int) (value * getResources().getDisplayMetrics().density);
    }

    private LinearLayout.LayoutParams spaced() {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.topMargin = dp(12);
        return params;
    }

    // ------------------------------------------------------------------
    // Permissions
    // ------------------------------------------------------------------
    private void requestMissingPermissions(boolean startWhenGranted) {
        boolean microphoneGranted = hasMicrophonePermission();
        boolean notificationsGranted = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                && ContextCompat.checkSelfPermission(this,
                Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED;
        boolean notificationsSupported = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU;

        String[] requested = permissionsToRequest(microphoneGranted, notificationsGranted,
                notificationsSupported);

        if (requested.length == 0) {
            if (startWhenGranted) RecordService.start(this);
            updatePermissions();
            return;
        }

        startAfterPermission = startWhenGranted;
        ActivityCompat.requestPermissions(this, requested, REQUEST_PERMISSIONS);
    }

    /** Permissions still needed before recording may start (empty = none). */
    static String[] permissionsToRequest(boolean microphoneGranted, boolean notificationsGranted,
            boolean notificationsSupported) {
        boolean needMicrophone = !microphoneGranted;
        boolean needNotifications = notificationsSupported && !notificationsGranted;
        if (needMicrophone && needNotifications) {
            return new String[]{Manifest.permission.RECORD_AUDIO,
                    Manifest.permission.POST_NOTIFICATIONS};
        }
        if (needMicrophone) return new String[]{Manifest.permission.RECORD_AUDIO};
        if (needNotifications) return new String[]{Manifest.permission.POST_NOTIFICATIONS};
        return new String[0];
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode != REQUEST_PERMISSIONS) return;
        boolean start = startAfterPermission;
        startAfterPermission = false;
        updatePermissions();
        if (start && hasMicrophonePermission()) {
            RecordService.start(this);
            bindService(new Intent(this, RecordService.class), serviceConnection, BIND_AUTO_CREATE);
        } else if (start) showState(RecordService.State.PERMISSION_NEEDED);
        else showState(service == null ? RecordService.State.STOPPED : service.getState());
    }

    private boolean hasMicrophonePermission() {
        return ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO)
                == PackageManager.PERMISSION_GRANTED;
    }

    private void updatePermissions() {
        String microphone = hasMicrophonePermission() ? getString(R.string.permission_mic_granted)
                : getString(R.string.permission_mic_needed);
        String notifications = Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU
                || ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                == PackageManager.PERMISSION_GRANTED
                ? getString(R.string.permission_notifications_granted)
                : getString(R.string.permission_notifications_needed);
        if (permissionView != null) {
            permissionView.setText(getString(R.string.permissions_status, microphone, notifications));
        }
        if (permissionCard != null) {
            permissionCard.setVisibility(hasMicrophonePermission() ? View.GONE : View.VISIBLE);
        }
    }

    private void showState(RecordService.State state) {
        running = state == RecordService.State.WAITING
                || state == RecordService.State.STREAMING;
        if (statusView != null) {
            int label = stateLabel(state, hasMicrophonePermission());
            statusView.setText(getString(label));
        }
        if (btnToggle != null) {
            btnToggle.setText(running ? R.string.action_stop : R.string.action_start);
        }
    }

    /** Label for a service state; without microphone permission the
     * permission-needed label always wins. */
    static int stateLabel(RecordService.State state, boolean microphoneGranted) {
        if (!microphoneGranted) return R.string.state_permission_needed;
        switch (state) {
            case WAITING: return R.string.state_waiting;
            case STREAMING: return R.string.state_streaming;
            case ERROR: return R.string.state_error;
            case PERMISSION_NEEDED: return R.string.state_permission_needed;
            default: return R.string.state_stopped;
        }
    }

    // ------------------------------------------------------------------
    // Wireless debugging helpers
    // ------------------------------------------------------------------
    /** Which help string to show for the current SDK (pure, testable). */
    static int wirelessHelpFor(int sdkInt) {
        return sdkInt >= Build.VERSION_CODES.R
                ? R.string.wireless_help_supported
                : R.string.wireless_help_usb;
    }

    private void openWirelessDebugging() {
        try {
            startActivity(new Intent(Settings.ACTION_WIRELESS_SETTINGS));
        } catch (Exception unavailable) {
            openDeveloperOptions();
        }
    }

    private void openDeveloperOptions() {
        Intent intent = new Intent(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS);
        try {
            startActivity(intent);
        } catch (Exception unavailable) {
            try {
                startActivity(new Intent(Settings.ACTION_SETTINGS));
            } catch (Exception ignored) {
                startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                        Uri.parse("package:" + getPackageName())));
            }
        }
    }
}
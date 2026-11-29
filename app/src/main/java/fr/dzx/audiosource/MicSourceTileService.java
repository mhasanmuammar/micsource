package fr.dzx.audiosource;

import android.Manifest;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.drawable.Icon;
import android.service.quicksettings.Tile;
import android.service.quicksettings.TileService;

import androidx.core.content.ContextCompat;

/**
 * Quick Settings tile that starts/stops MicSource from the notification shade.
 *
 * Requires API 24+ (TileService); on older devices the tile is simply absent.
 * Tapping toggles recording when microphone permission is granted, otherwise it
 * opens {@link MainActivity} so the user can grant it. Tile state mirrors
 * {@link RecordService#currentState()}.
 */
public class MicSourceTileService extends TileService {

    @Override
    public void onStartListening() {
        super.onStartListening();
        refresh();
    }

    @Override
    public void onClick() {
        super.onClick();
        if (hasMicrophonePermission()) {
            if (isActive(RecordService.currentState())) {
                RecordService.stop(this);
            } else {
                RecordService.start(this);
            }
        } else {
            Intent open = new Intent(this, MainActivity.class)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            try {
                startActivityAndCollapse(open);
            } catch (Exception unavailable) {
                startActivity(open);
            }
        }
        refresh();
    }

    private void refresh() {
        Tile tile = getQsTile();
        if (tile == null) {
            return;
        }
        boolean active = isActive(RecordService.currentState());
        tile.setState(active ? Tile.STATE_ACTIVE : Tile.STATE_INACTIVE);
        tile.setLabel(getString(active ? R.string.tile_active : R.string.tile_inactive));
        tile.setIcon(Icon.createWithResource(this, R.drawable.ic_microphone));
        tile.updateTile();
    }

    private boolean hasMicrophonePermission() {
        return ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO)
                == PackageManager.PERMISSION_GRANTED;
    }

    /**
     * Pure state -> active mapping (unit-testable without an Android runtime):
     * WAITING and STREAMING mean MicSource is running.
     */
    static boolean isActive(RecordService.State state) {
        return state == RecordService.State.WAITING
                || state == RecordService.State.STREAMING;
    }
}
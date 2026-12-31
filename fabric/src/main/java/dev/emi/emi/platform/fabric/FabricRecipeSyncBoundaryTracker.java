package dev.emi.emi.platform.fabric;

/**
 * Tracks Fabric recipe-sync boundary markers on the client thread to detect
 * an authoritative empty recipe synchronization cycle without affecting the
 * normal non-empty {@code ClientRecipeSynchronizedEvent} path.
 */
public final class FabricRecipeSyncBoundaryTracker {
	private Object pendingConnection;

	public void onSyncStart(Object connection) {
		pendingConnection = connection;
	}

	public void onRecipesSynchronized() {
		pendingConnection = null;
	}

	public void onDisconnect() {
		pendingConnection = null;
	}

	/**
	 * Completes a boundary cycle for {@code connection} and clears any pending
	 * start marker.
	 *
	 * @return {@code true} only when a pending start for the same connection
	 *         completed with no recipes received in between.
	 */
	public boolean onSyncEnd(Object connection) {
		boolean shouldPublishEmpty = connection != null && pendingConnection == connection;
		pendingConnection = null;
		return shouldPublishEmpty;
	}

	boolean hasPendingSync() {
		return pendingConnection != null;
	}
}

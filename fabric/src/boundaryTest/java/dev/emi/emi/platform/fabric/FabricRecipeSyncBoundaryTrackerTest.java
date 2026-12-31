package dev.emi.emi.platform.fabric;

/**
 * Isolated executable tests compiled directly against production
 * {@link FabricRecipeSyncBoundaryTracker}.
 */
public final class FabricRecipeSyncBoundaryTrackerTest {
	private static int passed = 0;

	public static void main(String[] args) {
		run("testUnmatchedEndDoesNotPublish", FabricRecipeSyncBoundaryTrackerTest::testUnmatchedEndDoesNotPublish);
		run("testDuplicateEndPublishesOnlyOnce", FabricRecipeSyncBoundaryTrackerTest::testDuplicateEndPublishesOnlyOnce);
		run("testNonemptySyncClearsPendingAndSuppressesEndPublish", FabricRecipeSyncBoundaryTrackerTest::testNonemptySyncClearsPendingAndSuppressesEndPublish);
		run("testEmptySyncPublishesOnce", FabricRecipeSyncBoundaryTrackerTest::testEmptySyncPublishesOnce);
		run("testDisconnectClearsPending", FabricRecipeSyncBoundaryTrackerTest::testDisconnectClearsPending);
		run("testDifferentConnectionDoesNotPublishAndClearsPending", FabricRecipeSyncBoundaryTrackerTest::testDifferentConnectionDoesNotPublishAndClearsPending);
		run("testNullConnectionNeverPublishes", FabricRecipeSyncBoundaryTrackerTest::testNullConnectionNeverPublishes);
		run("testSuccessiveCyclesAcrossReloadsAndReconnects", FabricRecipeSyncBoundaryTrackerTest::testSuccessiveCyclesAcrossReloadsAndReconnects);

		System.out.println("ALL " + passed + " FABRIC RECIPE SYNC BOUNDARY TESTS PASSED");
	}

	private static void run(String name, Runnable test) {
		test.run();
		passed++;
		System.out.println("[PASS] " + name);
	}

	private static void testUnmatchedEndDoesNotPublish() {
		FabricRecipeSyncBoundaryTracker tracker = new FabricRecipeSyncBoundaryTracker();
		Object connection = new Object();

		assertFalse(tracker.hasPendingSync(), "fresh tracker should not have pending sync");
		assertFalse(tracker.onSyncEnd(connection), "unmatched end must not publish empty map");
		assertFalse(tracker.hasPendingSync(), "pending must remain clear after unmatched end");
	}

	private static void testDuplicateEndPublishesOnlyOnce() {
		FabricRecipeSyncBoundaryTracker tracker = new FabricRecipeSyncBoundaryTracker();
		Object connection = new Object();

		tracker.onSyncStart(connection);
		assertTrue(tracker.hasPendingSync(), "start should mark pending");
		assertTrue(tracker.onSyncEnd(connection), "first matching end should publish empty map");
		assertFalse(tracker.hasPendingSync(), "matching end should clear pending");
		assertFalse(tracker.onSyncEnd(connection), "duplicate end must not publish again");
	}

	private static void testNonemptySyncClearsPendingAndSuppressesEndPublish() {
		FabricRecipeSyncBoundaryTracker tracker = new FabricRecipeSyncBoundaryTracker();
		Object connection = new Object();

		tracker.onSyncStart(connection);
		assertTrue(tracker.hasPendingSync(), "start should mark pending");
		tracker.onRecipesSynchronized();
		assertFalse(tracker.hasPendingSync(), "ClientRecipeSynchronizedEvent should clear pending");
		assertFalse(tracker.onSyncEnd(connection), "end after recipes received must not publish empty map");
	}

	private static void testEmptySyncPublishesOnce() {
		FabricRecipeSyncBoundaryTracker tracker = new FabricRecipeSyncBoundaryTracker();
		Object connection = new Object();
		int emptyPublishes = 0;

		tracker.onSyncStart(connection);
		if (tracker.onSyncEnd(connection)) {
			emptyPublishes++;
		}

		assertEquals(1, emptyPublishes, "empty sync cycle should publish once");
		assertFalse(tracker.hasPendingSync(), "pending should be cleared after end");
	}

	private static void testDisconnectClearsPending() {
		FabricRecipeSyncBoundaryTracker tracker = new FabricRecipeSyncBoundaryTracker();
		Object connection = new Object();

		tracker.onSyncStart(connection);
		assertTrue(tracker.hasPendingSync(), "start should mark pending");
		tracker.onDisconnect();
		assertFalse(tracker.hasPendingSync(), "disconnect must clear pending");
		assertFalse(tracker.onSyncEnd(connection), "end after disconnect must not publish");
	}

	private static void testDifferentConnectionDoesNotPublishAndClearsPending() {
		FabricRecipeSyncBoundaryTracker tracker = new FabricRecipeSyncBoundaryTracker();
		Object connectionA = new Object();
		Object connectionB = new Object();

		tracker.onSyncStart(connectionA);
		assertFalse(tracker.onSyncEnd(connectionB), "end for a different connection must not publish");
		assertFalse(tracker.hasPendingSync(), "mismatched end must clear stale pending");
		assertFalse(tracker.onSyncEnd(connectionA), "stale original connection end must not publish afterward");

		// A new start for connectionB replaces any unclosed start from connectionA.
		tracker.onSyncStart(connectionA);
		tracker.onSyncStart(connectionB);
		assertFalse(tracker.onSyncEnd(connectionA), "older connection end must not match newer start");
		assertFalse(tracker.onSyncEnd(connectionB), "pending was cleared on end");
	}

	private static void testNullConnectionNeverPublishes() {
		FabricRecipeSyncBoundaryTracker tracker = new FabricRecipeSyncBoundaryTracker();
		Object connection = new Object();

		tracker.onSyncStart(null);
		assertFalse(tracker.hasPendingSync(), "null start must not mark pending");
		assertFalse(tracker.onSyncEnd(null), "null end must not publish");

		tracker.onSyncStart(connection);
		assertFalse(tracker.onSyncEnd(null), "null end must not publish even when pending");
		assertFalse(tracker.hasPendingSync(), "null end must clear pending");
	}

	private static void testSuccessiveCyclesAcrossReloadsAndReconnects() {
		FabricRecipeSyncBoundaryTracker tracker = new FabricRecipeSyncBoundaryTracker();
		Object connection1 = new Object();
		Object connection2 = new Object();

		// Cycle 1: non-empty initial join
		tracker.onSyncStart(connection1);
		tracker.onRecipesSynchronized();
		assertFalse(tracker.onSyncEnd(connection1), "cycle 1 non-empty should not publish empty");

		// Cycle 2: /reload removes all recipes -> empty
		tracker.onSyncStart(connection1);
		assertTrue(tracker.onSyncEnd(connection1), "cycle 2 empty reload should publish empty");

		// Cycle 3: /reload restores recipes -> non-empty
		tracker.onSyncStart(connection1);
		tracker.onRecipesSynchronized();
		assertFalse(tracker.onSyncEnd(connection1), "cycle 3 non-empty reload should not publish empty");

		// Cycle 4: /reload removes all recipes again -> empty
		tracker.onSyncStart(connection1);
		assertTrue(tracker.onSyncEnd(connection1), "cycle 4 second empty reload should publish empty");

		// Disconnect and reconnect to a new connection with empty recipes
		tracker.onDisconnect();
		tracker.onSyncStart(connection2);
		assertTrue(tracker.onSyncEnd(connection2), "cycle 5 empty sync on new connection should publish empty");
		assertFalse(tracker.onSyncEnd(connection2), "duplicate end on new connection must not publish again");
	}

	private static void assertTrue(boolean condition, String message) {
		if (!condition) {
			throw new AssertionError("Expected true: " + message);
		}
	}

	private static void assertFalse(boolean condition, String message) {
		if (condition) {
			throw new AssertionError("Expected false: " + message);
		}
	}

	private static void assertEquals(int expected, int actual, String message) {
		if (expected != actual) {
			throw new AssertionError(message + " (expected=" + expected + ", actual=" + actual + ")");
		}
	}
}

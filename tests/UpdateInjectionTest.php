<?php

use Brain\Monkey;
use Brain\Monkey\Functions;
use PHPUnit\Framework\TestCase;

/**
 * Covers how the updater writes itself into WordPress's update transients.
 */
final class UpdateInjectionTest extends TestCase {

	private const PLUGIN_FILE = WP_CONTENT_DIR . '/plugins/my-plugin/my-plugin.php';
	private const PLUGIN_SLUG = 'my-plugin/my-plugin.php';
	private const THEME_FILE  = WP_CONTENT_DIR . '/themes/my-theme/functions.php';
	private const THEME_SLUG  = 'my-theme';

	protected function setUp(): void {
		parent::setUp();
		Monkey\setUp();

		Functions\when( 'add_action' )->justReturn( true );
		Functions\when( 'is_wp_error' )->justReturn( false );

		// A cached GitHub release for version 1.1.0.
		Functions\when( 'get_transient' )->justReturn(
			[
				'tag_name'    => 'v1.1.0',
				'zipball_url' => 'https://api.github.com/repos/owner/repo/zipball/v1.1.0',
				'assets'      => [],
			]
		);
	}

	protected function tearDown(): void {
		Monkey\tearDown();
		parent::tearDown();
	}

	private function plugin_updater( string $header_version ): GitHubUpdater {
		Functions\when( 'plugin_basename' )->justReturn( self::PLUGIN_SLUG );
		Functions\when( 'get_file_data' )->justReturn(
			[
				'Name'        => 'My Plugin',
				'Version'     => $header_version,
				'RequiresWP'  => '',
				'RequiresPHP' => '',
				'TestedWP'    => '',
			]
		);

		return new GitHubUpdater( self::PLUGIN_FILE, 'owner/repo', 'token' );
	}

	private function theme_updater( string $header_version ): GitHubUpdater {
		$theme = new class( $header_version ) {
			public function __construct( private string $version ) {}
			public function exists(): bool {
				return true;
			}
			public function get( string $key ): string {
				return 'Version' === $key ? $this->version : '';
			}
		};
		Functions\when( 'wp_get_theme' )->justReturn( $theme );

		return new GitHubUpdater( self::THEME_FILE, 'owner/repo', 'token' );
	}

	private function transient( string $slug, string $installed_version ): object {
		return (object) [
			'checked'   => [ $slug => $installed_version ],
			'response'  => [],
			'no_update' => [],
		];
	}

	public function test_plugin_older_than_release_is_offered_the_update(): void {
		$updater   = $this->plugin_updater( '1.0.0' );
		$transient = $updater->inject_plugin_update( $this->transient( self::PLUGIN_SLUG, '1.0.0' ) );

		$this->assertArrayHasKey( self::PLUGIN_SLUG, $transient->response );
		$this->assertSame( '1.1.0', $transient->response[ self::PLUGIN_SLUG ]->new_version );
		$this->assertArrayNotHasKey( self::PLUGIN_SLUG, $transient->no_update );
	}

	/**
	 * WordPress rebuilds the update transient in the same request that ran the
	 * upgrade (upgrader_process_complete → wp_update_plugins). The updater was
	 * built before the upgrade, so its header version is stale; the version in
	 * $transient->checked, read from disk, must win.
	 */
	public function test_plugin_just_upgraded_in_this_request_is_not_offered_the_update_again(): void {
		$updater   = $this->plugin_updater( '1.0.0' );
		$transient = $updater->inject_plugin_update( $this->transient( self::PLUGIN_SLUG, '1.1.0' ) );

		$this->assertArrayNotHasKey( self::PLUGIN_SLUG, $transient->response );
		$this->assertArrayHasKey( self::PLUGIN_SLUG, $transient->no_update );
		$this->assertSame( '1.1.0', $transient->no_update[ self::PLUGIN_SLUG ]->new_version );
	}

	public function test_plugin_missing_from_checked_falls_back_to_header_version(): void {
		$updater   = $this->plugin_updater( '1.0.0' );
		$transient = $updater->inject_plugin_update( $this->transient( 'other/other.php', '9.9.9' ) );

		$this->assertArrayHasKey( self::PLUGIN_SLUG, $transient->response );
	}

	public function test_theme_older_than_release_is_offered_the_update(): void {
		$updater   = $this->theme_updater( '1.0.0' );
		$transient = $updater->inject_theme_update( $this->transient( self::THEME_SLUG, '1.0.0' ) );

		$this->assertArrayHasKey( self::THEME_SLUG, $transient->response );
		$this->assertSame( '1.1.0', $transient->response[ self::THEME_SLUG ]['new_version'] );
	}

	public function test_theme_just_upgraded_in_this_request_is_not_offered_the_update_again(): void {
		$updater   = $this->theme_updater( '1.0.0' );
		$transient = $updater->inject_theme_update( $this->transient( self::THEME_SLUG, '1.1.0' ) );

		$this->assertArrayNotHasKey( self::THEME_SLUG, $transient->response );
		$this->assertArrayHasKey( self::THEME_SLUG, $transient->no_update );
		$this->assertSame( '1.1.0', $transient->no_update[ self::THEME_SLUG ]['new_version'] );
	}
}

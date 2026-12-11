<?php
/**
 * PHPUnit bootstrap. WordPress functions are stubbed per test with Brain Monkey,
 * so only the constants GitHubUpdater.php reads at load time are defined here.
 */

require_once dirname( __DIR__ ) . '/vendor/autoload.php';

define( 'ABSPATH', '/tmp/wordpress/' );
define( 'WP_CONTENT_DIR', '/tmp/wordpress/wp-content' );
define( 'MINUTE_IN_SECONDS', 60 );

require_once dirname( __DIR__ ) . '/GitHubUpdater.php';

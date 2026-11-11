#!/usr/bin/php
<?php
// pbx-portal-setsecret — sets the SIP secret of ONE pjsip extension through the FreePBX BMO API (09.11.2026, used by pbx-portal-helper
// ext.rotate_secret). The same path the FreePBX device form uses: getDevice -> delDevice(edit) -> addDevice(edit), every other setting kept.
// Input: one JSON object on stdin {"ext": "201", "secret": "..."}. Output: the last stdout line is "RESULT:ok" or "RESULT:<code>".
// Never prints the secret. Does not reload: the caller runs `fwconsole reload`.
if (php_sapi_name() !== 'cli' || posix_geteuid() !== 0) { fwrite(STDOUT, "RESULT:bad_env\n"); exit(2); }
$in = json_decode(stream_get_contents(STDIN, 4096), true);
$ext = is_array($in) && isset($in['ext']) && is_string($in['ext']) ? $in['ext'] : '';
$sec = is_array($in) && isset($in['secret']) && is_string($in['secret']) ? $in['secret'] : '';
unset($in);
if (!preg_match('/^[0-9]{2,6}$/', $ext) || !preg_match('/^[A-Za-z0-9]{24,64}$/', $sec)) { fwrite(STDOUT, "RESULT:bad_request\n"); exit(1); }

$bootstrap_settings = array('freepbx_auth' => false);
ob_start();
include '/etc/freepbx.conf';
ob_end_clean();

function kv($values) {                      // = Core::kvArrayifyDeviceValues (private there)
	$r = array(); $flag = 2;
	foreach ($values as $k => $v) {
		if ($k === 'id' || $k === 'tech') { continue; }
		$r[$k] = array('value' => $v, 'flag' => $flag++);
	}
	return $r;
}

$core = \FreePBX::Core();
$orig = $core->getDevice($ext);
if (empty($orig) || ($orig['tech'] ?? '') !== 'pjsip' || !isset($orig['secret'])) { fwrite(STDOUT, "RESULT:unknown_ext\n"); exit(1); }
$dev = $orig;
$dev['secret'] = $sec;
if (array_key_exists('secret_origional', $dev)) { $dev['secret_origional'] = $sec; }   // do not leave the old secret behind
$core->delDevice($ext, true);
try {
	$core->addDevice($ext, 'pjsip', kv($dev), true);
} catch (\Throwable $e) {
	// put the device back exactly as it was, so the extension never disappears
	try { $core->delDevice($ext, true); } catch (\Throwable $e2) {}
	try { $core->addDevice($ext, 'pjsip', kv($orig), true); fwrite(STDOUT, "RESULT:write_failed_restored\n"); }
	catch (\Throwable $e3) { fwrite(STDOUT, "RESULT:write_failed_NOT_restored\n"); }
	exit(1);
}
$chk = $core->getSipSecret($ext);
if (empty($chk) || !hash_equals($sec, (string)$chk[0]['data'])) { fwrite(STDOUT, "RESULT:verify_failed\n"); exit(1); }
needreload();
fwrite(STDOUT, "RESULT:ok\n");
exit(0);

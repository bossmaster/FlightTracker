<?php
// Add settings that are new in this version to an existing template; keep every saved value.
[, $new, $old] = $argv;
$from = new DOMDocument();
$to = new DOMDocument();
libxml_use_internal_errors(true);
foreach ([[$from, $new], [$to, $old]] as [$doc, $file]) {
    $text = @file_get_contents($file);
    if ($text !== false && $text !== '' && $doc->loadXML($text)) continue;
    $e = libxml_get_last_error();      // the problem and line number only, never your settings
    $why = $text === false ? "can't open it" : ($e ? trim($e->message) . " (line $e->line)" : "it is empty");
    exit("Could not read $file: $why. Nothing changed.\n");
}
$have = [];
foreach ($to->getElementsByTagName('Config') as $c) $have[$c->getAttribute('Target')] = true;
$added = [];
foreach ($from->getElementsByTagName('Config') as $c) {
    if (isset($have[$c->getAttribute('Target')])) continue;
    $to->documentElement->appendChild($to->importNode($c, true));
    $added[] = $c->getAttribute('Name');
}
if (!$added) exit("Your template already has every setting.\n");
if (!copy($old, "$old.bak") || !$to->save($old)) exit("Could not save the template.\n");
echo "Added to your template: " . implode(", ", $added) . "\nDocker tab: Edit flight-tracker, set what you want, then Apply.\n";

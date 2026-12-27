<?php
// Add settings that are new in this version to an existing template; keep every saved value.
[, $new, $old] = $argv;
$from = new DOMDocument();
$to = new DOMDocument();
if (!$from->load($new) || !$to->load($old)) exit("Could not read the template; nothing changed.\n");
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

<?php
$text = isset($_GET['text'])?$_GET['text']:'https://bookcpd.com';

$command = escapeshellcmd("/usr/bin/python qrc.py $text");
$output = shell_exec($command);
echo $output;
echo '<img src ="/qrc/images/'.$output.'">';
echo 'done2';

?>

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
Add-Type -AssemblyName System.Windows.Forms
$owner = New-Object System.Windows.Forms.NativeWindow
$owner.AssignHandle([IntPtr]([long]$env:BATCHMUXER_PICK_OWNER))
$selected = @()
try {
    if ($env:BATCHMUXER_PICK_FOLDER -eq '1') {
        $dialog = New-Object System.Windows.Forms.FolderBrowserDialog
        $dialog.Description = $env:BATCHMUXER_PICK_TITLE
        $dialog.SelectedPath = $env:BATCHMUXER_PICK_START
        $dialog.ShowNewFolderButton = $true
        if ($dialog.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) {
            $selected = @($dialog.SelectedPath)
        }
    } else {
        $dialog = New-Object System.Windows.Forms.OpenFileDialog
        $dialog.Title = $env:BATCHMUXER_PICK_TITLE
        $dialog.InitialDirectory = $env:BATCHMUXER_PICK_START
        $dialog.Multiselect = $env:BATCHMUXER_PICK_MULTIPLE -eq '1'
        $dialog.RestoreDirectory = $true
        if ($dialog.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) {
            $selected = @($dialog.FileNames)
        }
    }
} finally {
    if ($dialog) { $dialog.Dispose() }
    $owner.ReleaseHandle()
}
ConvertTo-Json -InputObject $selected -Compress

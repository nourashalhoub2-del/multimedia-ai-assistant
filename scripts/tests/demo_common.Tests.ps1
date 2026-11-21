# Pester tests (3.4-compatible syntax) for the pure process-ownership check used by
# demo_start.ps1 / demo_stop.ps1. Run:  Invoke-Pester scripts\tests
. (Join-Path $PSScriptRoot '..\demo_common.ps1')

$root = 'C:\work\multimedia-ai-assistant'

Describe 'Test-ViewSenseRepoProcess' {
    It 'accepts this repo''s uvicorn backend' {
        Test-ViewSenseRepoProcess -Kind backend -Name 'python.exe' -RepoRoot $root `
            -CommandLine 'python -m uvicorn app.main:app --host 0.0.0.0 --port 8000' -ExecutablePath 'C:\Python312\python.exe' |
            Should Be $true
    }
    It 'accepts a python from this repo''s venv (uvicorn --reload child)' {
        Test-ViewSenseRepoProcess -Kind backend -Name 'python.exe' -RepoRoot $root `
            -CommandLine 'python -c "from multiprocessing.spawn import spawn_main"' `
            -ExecutablePath "$root\backend\.venv\Scripts\python.exe" | Should Be $true
    }
    It 'rejects another python server on 8000' {
        Test-ViewSenseRepoProcess -Kind backend -Name 'python.exe' -RepoRoot $root `
            -CommandLine 'python -m http.server 8000' -ExecutablePath 'C:\Python312\python.exe' | Should Be $false
    }
    It 'rejects non-python processes even with a matching command line' {
        Test-ViewSenseRepoProcess -Kind backend -Name 'java.exe' -RepoRoot $root `
            -CommandLine 'java uvicorn app.main:app' -ExecutablePath 'C:\java\java.exe' | Should Be $false
    }
    It 'rejects a sibling folder that shares the repo prefix' {
        Test-ViewSenseRepoProcess -Kind backend -Name 'python.exe' -RepoRoot $root `
            -CommandLine 'python other.py' -ExecutablePath 'C:\work\multimedia-ai-assistant-old\python.exe' | Should Be $false
    }
    It 'accepts Vite from this repo''s dashboard' {
        Test-ViewSenseRepoProcess -Kind dashboard -Name 'node.exe' -RepoRoot $root `
            -CommandLine "node $root\frontend\dashboard\node_modules\vite\bin\vite.js" -ExecutablePath 'C:\node\node.exe' |
            Should Be $true
    }
    It 'rejects another node app' {
        Test-ViewSenseRepoProcess -Kind dashboard -Name 'node.exe' -RepoRoot $root `
            -CommandLine 'node C:\other\server.js' -ExecutablePath 'C:\node\node.exe' | Should Be $false
    }
}

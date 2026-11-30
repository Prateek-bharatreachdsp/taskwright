# Third-party notices

## pallets/click

Task packages build on https://github.com/pallets/click at release 8.5.1
(commit cf19179e8e2fd54c601378cec9e0d21bb12b6fb1). Click's source is not copied
into this repository: each task's Dockerfile fetches it at build time. Solution
patches and recorded model answers contain context lines and excerpts from Click,
which remain under Click's BSD-3-Clause licence:

```
Copyright 2014 Pallets

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are
met:

1.  Redistributions of source code must retain the above copyright
    notice, this list of conditions and the following disclaimer.

2.  Redistributions in binary form must reproduce the above copyright
    notice, this list of conditions and the following disclaimer in the
    documentation and/or other materials provided with the distribution.

3.  Neither the name of the copyright holder nor the names of its
    contributors may be used to endorse or promote products derived from
    this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
"AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A
PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED
TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR
PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

## Tools used at run time, not redistributed

| Tool | Use | Licence |
| --- | --- | --- |
| Harbor 0.25 | task format and runner | Apache-2.0 |
| pytest, pluggy, iniconfig, packaging, Pygments | test runner inside task images | MIT, MIT, MIT, Apache-2.0/BSD, BSD |
| flit_core | build backend of Click | BSD-3-Clause |
| Docker official `python` image | base image of every task | see image documentation |
| Claude Code CLI, Claude models | writing specifications, code and tests | commercial, Anthropic |

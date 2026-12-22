// The classic console became part of the shell in 0.9.0: an old bookmark (and a token in its
// fragment) lands on the shell. The meta refresh in console.html covers a browser without script.
"use strict";
location.replace(`./${location.hash}`);

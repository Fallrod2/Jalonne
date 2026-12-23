/* Linked only into sanitizer builds, through LDFLAGS. Most suites start j with a
 * fresh environment, so these defaults must be compiled in. Status 86 is not a
 * status that j returns, so a finding cannot pass as an expected failure. */
const char *__asan_default_options(void);
const char *__ubsan_default_options(void);

const char *__asan_default_options(void)
{
    return "halt_on_error=1:exitcode=86";
}

const char *__ubsan_default_options(void)
{
    return "halt_on_error=1:exitcode=86";
}

#ifndef JARVIS_DOCTOR_H
#define JARVIS_DOCTOR_H

/* argv starts with the subcommand. Never creates state or contacts a remote. */
int doctor(int argc, char **argv);

#endif

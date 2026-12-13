// QR TIME: "play this film" from Home Assistant (see casaha.c).
#ifndef QRT_CASAHA_H
#define QRT_CASAHA_H
#include <stddef.h>
int  casaha_tocar(const char *tipo, const char *q);          // UI thread; 1 = being looked up
int  casaha_pegar(char *imdb, size_t n);                     // app loop: 1 = an id to open and play
int  casaha_tocar_alt(const char *tipo, const char *q, const char *q2);
int  casaha_tocar_modo(const char *tipo, const char *q, const char *q2, const char *modo);   // modo: "", lista, ultimo, aleatorio
int  casaha_pegar_modo(char *imdb, size_t n, char *modo, size_t nm);   // q2: the title's other name (Arabic / English)
void casaha_normalizar(const char *t, char *d, size_t n);       // transliteration-tolerant title key
void casaha_canal(const char *nome);                         // a live channel by name (TV link "canal")
int  casaha_pegar_canal(char *nome, size_t n);               // app loop
void casaha_busca(const char *q);                            // words for the search screen (tocar modo=busca)
int  casaha_pegar_busca(char *q, size_t n);                  // app loop
int  casaha_pendente(void);                                  // a request being looked up or waiting to open
// app.c: the account's own titles first (Continue watching, history, home
// rows); 1 = `id` is the one to play.
void casaha_definir_local(int (*f)(const char *q, const char *tipo, char *id, size_t n));
int  casaha_entre_tipos(const char *jFilme, const char *jSerie, const char *q, char *imdb, size_t n);   // tests
int  casaha_escolher(const char *json, const char *q, char *imdb, size_t n);   // tests
void casaha_teste_base(const char *base);                    // tests
#endif

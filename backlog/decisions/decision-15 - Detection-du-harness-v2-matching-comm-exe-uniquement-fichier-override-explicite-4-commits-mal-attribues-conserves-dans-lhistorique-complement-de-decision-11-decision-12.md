---
id: decision-15
title: >-
  Detection du harness v2 : matching comm/exe uniquement + fichier override
  explicite ; 4 commits mal attribues conserves dans l'historique - complement
  de decision-11/decision-12
date: '2026-12-20T21:03:00Z'
status: accepted
---
# Decision : detection du harness v2 (matching comm/exe uniquement + fichier override explicite) et conservation de 4 commits mal attribues dans l'historique - complement de decision-11/decision-12

## Context
decision-11 definit l'identite (proprietaire + trailer Co-Authored-By nommant le harness) et decision-12 definit le mecanisme de detection initial : hook git global prepare-commit-msg dont la detection /proc comparait comm ET cmdline complet des ancetres. Bug constate : le chemin du depot /home/antoine/Projets/hermes-xmpp-plugin contient "hermes", ce qui place "hermes" dans la cmdline de git/rtk/sh (les premiers ancetres inspectes) ; les commits realises sous Vibe ont donc ete estampilles "Hermes Agent". Aucune variable VIBE_*/HERMES_* n'etant definie dans ce shell, le repli env ne s'est jamais declenche. Reproduit dans un depot jetable dont le chemin contenait "hermes".

## Decision
1. COMPLEMENT (rectification de la clause de detection de decision-12, PAS un supersede) : la detection v2 du harness pour le trailer Co-Authored-By (decision-11) utilise le meme hook global ~/.config/git/hooks/prepare-commit-msg (core.hooksPath inchange), avec le nouvel ordre de detection :
   - (0) fichier d'override explicite ~/.config/git/harness-override (premiere ligne = vibe|opencode|codex|hermes ou trailer complet "Name <email>") — priorite la plus haute ;
   - (1) parcours des ancetres /proc en ne comparant QUE comm et le basename de /proc/<pid>/exe, JAMAIS la cmdline ;
   - (2) variables d'environnement (VIBE_SESSION/VIBE_HOME, CODEX_SESSION_ID/CODEX_HOME, HERMES_HOME, OPENCODE_CONFIG_DIR/OPENCODE_CLIENT) ;
   - (3) repli = omettre le trailer plutot que de mal attribuer.
2. Le hook ne touche JAMAIS a l'auteur/commetteur (toujours AntoineVe <antoine@van-elstraete.net>) ni au GPG (commit.gpgsign=false inchange, decision-5 clause release inchangee).
3. Emails de trailer inchanges, confirmes par le proprietaire : Vibe <vibe@antoineve.me>, OpenCode <opencode@antoineve.me>, Codex <codex@antoineve.me>, Hermes Agent <hephaistos@antoineve.me>.
4. Les 4 commits suivants de main, estampilles "Hermes Agent <hephaistos@antoineve.me>" mais produits en realite sous Vibe, sont DELIBEREMENT CONSERVES dans l'historique (pas de reecriture) : 25a6261, ab81d76, 0cdafae, 57bb187. Raison : main est protegee (PR-only) et miroiree vers GitHub ; une reecriture exigerait rebase + force-push sur les deux remotes et casserait les references de PR.
5. Verifie dans un depot jetable (chemin contenant "hermes", depuis supprime) : ancien hook -> "Hermes Agent" ; nouveau hook -> "Vibe <vibe@antoineve.me>" ; override "Hermes Agent" -> "Hermes Agent <hephaistos@antoineve.me>" ; override retire -> "Vibe". 4/4 conforme.

## Consequences
- La detection ne depend plus jamais de la cmdline des processus (source de la fausse attribution liee au chemin du depot) ; l'override explicite permet de corriger ponctuellement l'attribution.
- En cas de detection incertaine, le trailer est omis : pas de fausse attribution.
- Les 4 SHAs ci-dessus restent visibles dans l'historique avec un trailer errone ; cette decision documente qu'il s'agit d'une conservation deliberate ("Laisser + documenter"), pas d'une validation de l'attribution.
- Aucun commit n'est signe GPG par defaut ; les signed release tags restent les seuls artefacts signes (decision-5).

## Alternatives rejetees
- Matching sur la cmdline complete des ancetres /proc (mechanisme initial de decision-12) : rejete, c'est le bug — la cmdline contient le chemin du depot et provoque la fausse attribution "Hermes Agent".
- Reecrire l'historique de main (rebase + force-push) pour corriger les 4 trailers : rejete par le proprietaire, main protegee et miroiree, risques de casser les references de PR.

## Suivi
Decision "Laisser + documenter" approuvee par le proprietaire (AntoineVe) le 2026-12-20, enregistrement via tech-writer le meme jour. Complement de decision-11/decision-12. Le miroir wiki (decision-14) publiera cette decision lors du prochain push sur main. Revoir uniquement si le mecanisme de detection v2 ou la liste des harness supportes change.


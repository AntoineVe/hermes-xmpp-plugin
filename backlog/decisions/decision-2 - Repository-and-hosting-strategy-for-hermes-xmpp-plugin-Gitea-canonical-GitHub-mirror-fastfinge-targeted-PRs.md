---
id: decision-2
title: >-
  Repository and hosting strategy for hermes-xmpp-plugin (Gitea canonical,
  GitHub mirror, fastfinge targeted PRs)
date: '2026-12-20T14:06:00Z'
status: accepted
---
# Decision : strategie d hebergement du depot hermes-xmpp-plugin (Gitea canonique, miroir GitHub, PR ciblees vers fastfinge)

## Contexte
Le plugin existe en plusieurs lignées : rebelcommand/hermes-xmpp-plugin est un snapshot public d une forge privee (ses propres commit messages le disent), non maintenu depuis le 2026-10-05, avec 3 PR ouvertes (toutes par AntoineVe, 2026-10-22) ; fastfinge/hermes-xmpp-plugin est la lignage vivante referencee par le catalogue de plugins hermes-agent (v0.6.6) ; la lignřed AntoineVe est en production sur la machine "Brawne". Evidence : la fork est 18 commits en avance sur rebelcommand ; compare AntoineVe vs fastfinge = aucun reseau de fork partage ; matrice de reconciliation produite le 2026-12-20 (clone chez /home/antoine/tmp/fastfinge-hermes-xmpp-plugin).

## Decision
1. Depot public canonique = Gitea git.antoineve.me/AntoineVe/hermes-xmpp-plugin (repo supprime et recree par le proprietaire comme repo public normal, miroir supprime ; SSH ssh://gitea@git.antoineve.me:8022/AntoineVe/hermes-xmpp-plugin.git). Le fork GitHub github.com/AntoineVe/hermes-xmpp-plugin devient un snapshot public en lecture seule via push-mirror Gitea -> GitHub. Les PR peuvent arriver via GitHub (le contributeur fork le miroir, ouvre une PR ; le mainteneur fetch pull/N/head, merge sur Gitea, le push-mirror synchronise GitHub) ou directement sur Gitea (PR activees). Jamais de merge directement sur le miroir GitHub.
2. rebelcommand/hermes-xmpp-plugin : ses 3 PR ouvertes (toutes par AntoineVe, 2026-10-22) seront fermees avec un pointeur vers le depot canonique Gitea ; aucune autre PR ne sera envoyee la-bas.
3. fastfinge/hermes-xmpp-plugin recoit UNIQUEMENT des ameliorations critiques et non structurelles en PR ciblees : join MUC avec await+timeout (XMPP_MUC_JOIN_TIMEOUT), redaction des fragments de cles AES-GCM dans les logs, dedup MAM/carbons, plafond de publication d avatar (200 KiB). AUCUN changement structurel du projet de fastfinge (pas de mention-gating, pas de politique OMEMO en room, pas de changement de packaging). Aucune PR publiee sans l approbation explicite du proprietaire.
4. La lignage AntoineVe porte DEPUIS fastfinge les implementations XEP-0444 (reactions), XEP-0461 (threads), XEP-0424 (retraction), XEP-0308 (edition de message). Le paquet d appels Jingle (~2900 lignes) N EST PAS porte (evaluation separee si besoin).
5. La licence reste MIT avec les copyright notices preserves.

## Consequences
- Le depot canonique est durable et auto-controle (Gitea perso), aligne sur la production (machine "Brawne").
- Les contributions externes passent par Gitea (canonique) ou par PR GitHub resolues sur Gitea ; GitHub reste un snapshot en lecture seule.
- La charge de maintenance de fastfinge reste limitee (PR ciblees, approbation prealable requise).
- Le portage depuis fastfinge couvre reactions/threads/retraction/edition ; les appels Jingle restent exclus de la lignage AntoineVe.

## Alternatives rejetees
- Garder rebelcommand comme canonique : rejete, c est structurellement un snapshot (PR mortes by design), non maintenu depuis 2026-10-05.
- Porter l integralite de fastfinge (y compris Jingle) : rejete, ~2900 lignes de Jingle hors perimetre, evaluation separee.
- Changements structurels chez fastfinge (mention-gating, OMEMO room, packaging) : rejetes, risquent de surcharger le mainteneur.

## Suivi
Decision prise et validee par l utilisateur (AntoineVe) le 2026-12-20 (GO explicite en session). Revoir si fastfinge cesse la maintenance ou si un besoin d appels Jingle emerge.

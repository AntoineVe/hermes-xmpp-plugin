---
id: decision-3
title: >-
  GitHub fork-network detach abandoned - Baba-Yagan fork watch - rebelcommand
  snapshot closed
date: '2026-12-20T14:18:00Z'
status: accepted
---
# Decision : detachement du fork network GitHub abandonne - Baba-Yagan sous surveillance - rebelcommand ferme

## Contexte
AntoineVe/hermes-xmpp-plugin est une fork de rebelcommand/hermes-xmpp-plugin sur GitHub. La tentative de detachement du fork network ("Leave fork network") est refusee par GitHub ("Can't leave the fork network because this fork has child forks") : Baba-Yagan/hermes-xmpp-plugin est une fork enfant (parent AntoineVe, branche unique main au merge-base 1619291d, 0 commit propre, 0 PR/issue ouverte, dernier push 2026-11-11 ; verifie via gh api compare : main de AntoineVe est 18 ahead, Baba-Yagan 0 ahead). Le detachement n est que cosmetique et la decision-2 a deja fait de Gitea le depot canonique. Le remote local "upstream" a deja ete supprime.

## Decision
1. Detachement du fork network rebelcommand ABANDONNE : GitHub refuse a cause du fork enfant Baba-Yagan ; aucune action supplementaire vers le reseau rebelcommand (le detachement est purement cosmetique et Gitea est deja canonique via decision-2).
2. WATCH : Baba-Yagan/hermes-xmpp-plugin est surveillee pour toute evolution upstreamable future (nouveaux commits ahead du merge-base, PR ouvertes vers AntoineVe, releases) ; rien a merger aujourd'hui. Rationale : c'est la seule fork enfant, elle pourrait redevenir active, et la surveillance est peu couteuse.
3. rebelcommand/hermes-xmpp-plugin reste un snapshot public mort ; ses 3 PR ont ete fermees le 2026-12-20 avec un pointeur vers le depot canonique Gitea ; aucune autre interaction.

## Consequences
- Aucune action requise vers le fork network rebelcommand ; le miroir GitHub reste un snapshot en lecture seule pousse depuis Gitea (decision-2).
- Une veille reguliere (watch) de Baba-Yagan/hermes-xmpp-plugin est maintenue ; toute activite upstreamable fera l'objet d'une evaluation separee.
- rebelcommand/hermes-xmpp-plugin est definitivement hors perimetre (PR fermees, aucune interaction future).

## Alternatives rejetees
- Forcer le detachement du fork network (supprimer/recreer le fork AntoineVe) : rejete, perte de l'historique des PR/issues du miroir et sans benefice fonctionnel puisque Gitea est canonique.

## Suivi
Decision prise par l utilisateur (AntoineVe) le 2026-12-20. Revoir si Baba-Yagan/hermes-xmpp-plugin publie des commits upstreamables ou des PR vers AntoineVe.

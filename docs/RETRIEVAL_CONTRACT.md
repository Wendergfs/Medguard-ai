# Contrat de recherche | Phase 2.5

La seule source du moteur est PostgreSQL, schéma corpus. Le moteur de métadonnées des sessions V4 reste distinct. Aucune copie dans evidence_passages. Les branches ne partagent pas d’ancêtre Git. 0f224f9 est la référence précédente de Rayen, 399bca9 et 76b073d sont les sources de la reprise sélective.

SearchResult signale la source et la résolution. Hit porte pid, doc, vid, body intégral, url, section, checksum SHA-256 du JSON canonique du texte, active, method, score lexical et corpus_version du run qui a introduit cette version. Une recherche active peut combiner plusieurs runs. Ce champ n’identifie donc pas un benchmark figé. Les RxCUI FDA du label sont distincts des ingrédients résolus par RxNorm. Une mention dans les métadonnées du label ne garantit pas une mention dans le passage.

Un identifiant entier historique dépend de la base d’origine. Pour migrer une annotation, retrouver le label par source_record_id, vérifier révision, date, empreinte et section puis comparer les segments et offsets avec les passages canoniques. Conserver la correspondance validée (base, entier, doc, vid, liste de pid) dans le manifeste d’annotation. Zéro correspondance ou plusieurs correspondances incertaines exigent une revue. Ne jamais convertir directement un entier en pid.

Seules les versions et les passages actifs sont admissibles. Un score classe des textes. Il ne valide ni preuve ni confiance clinique. Une erreur de source doit être signalée, sans substitution automatique par une fixture.

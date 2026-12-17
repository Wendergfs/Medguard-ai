# Versioning et synchronisation

## Identité

Les identifiants sont des SHA-256 de valeurs JSON canoniques UTF-8 (clés ordonnées, séparateurs compacts). Le SHA-256 brut de la page porte sur les octets JSON archivés avant parsing.

- doc dérive de la source et du set_id, ou du label id avec un domaine de hash distinct si le set_id manque. Sans label id, rejet. Un changement de label sans set_id ne permet pas de rapprocher deux publications.
- content couvre tout le record, y compris métadonnées, dates, révision et texte. Deux corrections à date identique peuvent ainsi coexister. Une modification uniquement cosmétique du record peut aussi créer une version.
- vid dérive de doc, content, stratégie words-v1, taille et overlap. Une modification du découpage crée une nouvelle représentation versionnée.
- pid dérive de vid, section, index de paragraphe, bornes et empreinte du texte. Un changement de version renouvelle donc tous les pid de cette version.
- corpus_version dérive des empreintes ordonnées des pages et de la configuration. Il identifie un snapshot de collecte, distinct du rid d’exécution. Deux nouvelles réponses peuvent différer par leur enveloppe API. Utiliser replay pour comparer à l’identique.

## Cycle

Une transaction par document verrouille la ligne logique. Un index unique partiel garantit une seule version active. Un premier vid est NEW. Le même vid actif est UNCHANGED. Une nouvelle version plus récente est UPDATED. La précédente reste consultable avec active=false, ainsi que ses passages. Une version historique revue reste SUPERSEDED. Une réapparition strictement identique à une ancienne version nécessite une revue, sans réactivation automatique.

Les numéros de révision numériques comparables priment, puis les dates numériques comparables, puis le temps de collecte UTC. Une version reçue en retard et reconnue plus ancienne est archivée sans remplacer la courante. En l’absence de métadonnées comparables, la chronologie de collecte est une approximation. La contrainte historique source_record_id + effective_time reste uniquement dans le module legacy.

Une erreur annule la transaction du document avec ses événements. Le rapport marque FAILED et le processus renvoie un code non nul. Les documents précédemment validés restent intacts. La reprise du même rid conserve les observations déjà écrites. Les statistiques de cycle sont cumulées pour ce rid. Les durées concernent la dernière tentative. Pour mesurer une deuxième ingestion indépendante, utiliser replay.

## Synchronisation future

Dans la transaction, INDEX désigne les nouveaux passages, DEACTIVATE les anciens et REINDEX les remplacements. Un consommateur devra relire l’état actif, rendre les applications idempotentes par seq et pid et conserver les versions historiques. La séquence fournit un ordre local, pas une garantie d’ordre de commit entre transactions concurrentes. Aucun consommateur, embedding ou index vectoriel n’est activé. Aucun retrait n’est inféré à partir d’un échantillon incomplet.

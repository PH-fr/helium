# Personnalisation de ph

- `product_name.txt` contient le nom affiché par le lanceur macOS et les chaînes de produit personnalisées.
- `strings.json` contient les textes anglais et français pour « À propos » et le navigateur par défaut. `{name}` reprend le nom du produit. `fr-CA` peut surcharger `fr` pour le français canadien. Les éléments `<ph>` portent l’année et les liens de crédits.
- `webui.patch` active les adresses internes `ph://` dans le navigateur. Le script de préparation adapte aussi les liens des catalogues de ressources.
- `safe-search.patch` impose le filtrage des recherches Google, DuckDuckGo, Bing, Brave Search, Ecosia et Startpage dans le moteur réseau de ph, y compris en navigation privée. Pour Bing, Brave Search, Ecosia et Startpage, la connexion au serveur strict de l’éditeur conserve l’adresse demandée et son identité TLS. Brave peut ensuite rediriger la recherche vers `safe.search.brave.com`. Le filtre strict de Startpage retire aussi l’accès à Anonymous View.
- `gpc.patch` active Global Privacy Control par défaut dans **Confidentialité et sécurité → Sécurité**. Il réutilise la préférence de profil de Helium et fixe le signal HTTP et JavaScript au début de la navigation principale. Après un changement de réglage, les onglets ouverts adoptent la nouvelle valeur au rechargement.
- `storage.patch` associe le profil macOS de ph à l’entrée `ph Storage Key` du trousseau.
- `downloads.patch` ajoute la fiche de confirmation des téléchargements macOS. Elle affiche la réputation pH du domaine quand l’installation dispose d’une session DPoP valide dans un profil normal. La consultation transmet le nom d’hôte à ph.fr et dure au plus deux secondes. L’utilisateur peut enregistrer le fichier quand la réputation est indisponible. Le contrat figure dans `ph.fr/docs/browser-device-api.md`.
- [Activation du navigateur ph](activation/README.md) décrit la WebUI embarquée, l’API v2 et le trousseau du pilote macOS.
- `cyber-demo.patch` ajoute le panneau natif **Démo cybersécurité** au profil macOS lancé avec `he cyber-demo`. Les services de test et le parcours sont décrits dans `ph.fr/tests/Integration/cyber-demo/README.md`.
- `sidebar.patch` intègre la barre latérale aux fenêtres ph. Les services et les apps ajoutées arrivent de ph.fr via l’API navigateur v2. Le catalogue et la sélection par officine nécessitent la migration `create_browser_app_catalog` dans ph.fr. Le JSON de démo se trouve dans `ph.fr/database/data/browser-sidebar-demo.json`.
- La barre de navigation du navigateur s’étend sur toute la largeur de la fenêtre. Les services commencent à la hauteur de la page web et le bouton d’accueil affiche le logo ph.fr. Chaque groupe dispose de cinq emplacements au plus. Le bouton « … » donne accès aux entrées qui dépassent la place disponible. Le bouton « + » ouvre le catalogue sur toute la zone de la page.
- `resources.txt` donne les emplacements pour le logo 32 px, le logo Retina 64 px et les icônes macOS. Place tes fichiers dans `custom/assets/` et décommente les lignes correspondantes.

Les dépôts macOS et Windows utilisent la préparation commune décrite dans le [guide du navigateur ph](../README.md). La personnalisation s’applique après les ressources et traductions Helium.

```zsh
source ./dev.sh
he custom
he build && he run
```

Après la compilation, vérifier « À propos » dans `ph://settings/help` et « Navigateur par défaut » dans `ph://settings/defaultBrowser` en français et en anglais. La version moteur est issue de Chromium. Les crédits mentionnent Helium, Chromium et les autres logiciels libres. L’identité de distribution, le profil, le trousseau et les mises à jour se configurent dans leurs fichiers de build macOS.

Le bundle `ph.app` produit par `he build` ouvre `~/Library/Application Support/ph` au lancement direct. `he run` et `he run-demo` ouvrent le même accueil embarqué `ph://ph-home/` avec l’API normale de ph.fr et le PostgreSQL local configuré dans `.env`. Le profil persistant `build/local-run/ph-local` conserve l’installation. Au premier lancement, entrez le code d’activation de l’officine. Le transport local valide automatiquement le SMS simulé. La connexion depuis l’accueil utilise les comptes habituels. Les builds de développement activent cette option via `ph_activation_enable_local`.

GitHub Actions compile l’accueil de `7-fr/ph.fr` au commit inscrit dans `ph/portal-revision.txt`. Si l’accès au dépôt source est restreint, le secret `PH_DASHBOARD_READ_TOKEN` fournit un accès en lecture. Les étapes de compilation suivantes utilisent les ressources déjà embarquées dans l’arbre Chromium.

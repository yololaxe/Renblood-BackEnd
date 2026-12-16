# Vérification en deux étapes des administrateurs

RENBLOOD propose de rattacher une application d’authentification au compte Google d’un administrateur. En mode obligatoire, les API web administratives contrôlent le deuxième facteur dans le jeton signé par Firebase. Les accès serveur Minecraft suivent leur authentification habituelle.

## Mise en service

1. Vérifier quels sites partagent le projet Firebase et mettre à jour leur écran de connexion avant tout enrôlement. Un compte enrôlé reçoit une demande de code sur les sites utilisant ce projet Firebase.
2. Vérifier les conditions et la facturation de Firebase Authentication avec Identity Platform, puis activer le fournisseur TOTP dans le projet choisi. [Configuration Firebase](https://firebase.google.com/docs/auth/web/totp-mfa) · [Tarifs Identity Platform](https://cloud.google.com/identity-platform/pricing)
3. Régler `ADMIN_MFA_MODE=optional` sur l’API de préproduction. Chaque administrateur peut configurer son application depuis **Mon dossier → Vérification en deux étapes**. Prévoir un second administrateur disposant d’une application fonctionnelle pour conserver un accès en cas de perte.
4. Vérifier que les clés acceptées pour l’administration Minecraft sont réservées aux serveurs. Le nouveau front utilise uniquement le jeton Firebase. Supprimer l’ancienne variable `VITE_API_KEY` des configurations web. Si elle contenait une clé privilégiée, la renouveler sur l’API et les serveurs Minecraft avant de rendre la MFA obligatoire. Un jeton Bearer Firebase reçu avec l’ancien en-tête web reste soumis aux contrôles de session.
5. Après avoir vérifié une reconnexion Google suivie du code, régler `ADMIN_MFA_MODE=required` en préproduction. Vérifier qu’une session Google seule est refusée par une API admin, que la session avec un code est acceptée et qu’un joueur et le serveur Minecraft accèdent toujours à leurs fonctions usuelles.
6. Utiliser le même ordre pour la production. Le mode par défaut `off` désactive l’obligation sur RENBLOOD. Un compte déjà enrôlé continue à présenter son deuxième facteur à Firebase.

Les codes et clés d’enrôlement sont saisis dans les pages de connexion prévues à cet effet. L’équipe gère toute récupération via la console Firebase après vérification de l’identité de l’administrateur.

## Périmètre et essai de recette

Les contrôles concernent les API Renblood des administrateurs connectés avec Firebase. Le panneau Django natif et les comptes de service Minecraft ont des mécanismes distincts. L’inscription d’une application et la validation de la session sont deux opérations différentes.

- En mode facultatif, ouvrir **Modifier ma fiche → Comptes associés → Vérification en deux étapes**. Confirmer le compte Google. Scanner le QR code local ou saisir la clé manuellement, puis confirmer le code. Annuler ou attendre l’expiration doit retirer la clé de la page.
- En mode obligatoire, partir de `/admin/atelier` avec une session Google seule. Contrôler que la fiche de jeu reste accessible. Se reconnecter, essayer un code erroné, puis saisir le bon code et retrouver l’atelier. Tester aussi le retour vers une page avec paramètres.
- Vérifier le support économie avec un modérateur, puis avec un administrateur sans et avec code. Tester le dossier personnel, les activités de groupe, les saisons et les bonus administratifs. Les écritures dans les réglages globaux et les nœuds de talents exigent le rôle Admin, y compris en mode facultatif.
- Garder un spectateur sur la table de dés. Lancer un dé depuis un administrateur vérifié. Seul le résultat est diffusé. Le front doit être actualisé avant de basculer le backend, car les anciens clients envoient des jets sans jeton. L’API HTTPS et le WebSocket sécurisé doivent partager le même hôte et port. Les tests locaux sur la boucle locale acceptent HTTP et WS.
- En cas d’incident de déploiement, revenir temporairement à `optional` sur l’API. Un appareil perdu nécessite toujours une récupération du facteur Firebase par un opérateur habilité.

Tests ciblés côté Django disponibles dans `utils.test_admin_mfa`, `utils.test_admin_access` et `lands.test_views`. Côté front, exécuter `npm run test:mfa`. Les vérifications simulées ne remplacent pas un essai sur le projet Firebase de recette.

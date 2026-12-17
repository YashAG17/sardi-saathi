// ---------------------------------------------------------------------------
// Sardi Saathi settings. After `sam deploy`, copy the 4 Outputs here.
// This file is NOT bundled, so you can edit it inside dist/ without rebuilding.
// ---------------------------------------------------------------------------
window.SARDI_CONFIG = {
  mode: 'cognito',                       // 'cognito' on AWS. The local dev server swaps in 'local'.
  apiUrl: 'https://YOUR-API-ID.execute-api.ap-southeast-2.amazonaws.com',
  region: 'ap-southeast-2',
  userPoolId: 'ap-southeast-2_XXXXXXXXX',
  userPoolClientId: 'YOUR-APP-CLIENT-ID',
  // Optional: your own banner photos (put files in the banners/ folder next to index.html).
  // Leave empty to use the built-in illustrated winter scenes.
  banners: [
    // { image: 'banners/night-shelter.jpg', credit: 'Photo: Name / Unsplash' },
  ],
};

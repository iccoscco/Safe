import { useEffect, useRef, useState } from 'react';

let googleLibrary;

function loadGoogleLibrary() {
  if (window.google?.accounts?.id) return Promise.resolve(window.google.accounts.id);

  googleLibrary ??= new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = 'https://accounts.google.com/gsi/client?hl=es-419';
    script.async = true;
    script.onload = () => {
      const identity = window.google?.accounts?.id;
      if (identity) resolve(identity);
      else reject(new Error('Google no pudo iniciar el acceso.'));
    };
    script.onerror = () => {
      script.remove();
      reject(new Error('No se pudo cargar el acceso con Google. Vuelve a cargar la página para reintentar.'));
    };
    document.head.append(script);
  }).catch(error => {
    googleLibrary = undefined;
    throw error;
  });

  return googleLibrary;
}

export function GoogleSignIn({ clientId, disabled, onCredential }) {
  const buttonRef = useRef(null);
  const onCredentialRef = useRef(onCredential);
  const [status, setStatus] = useState('Cargando acceso con Google…');

  useEffect(() => {
    onCredentialRef.current = onCredential;
  }, [onCredential]);

  useEffect(() => {
    const button = buttonRef.current;
    let active = true;

    async function renderButton() {
      try {
        if (!window.isSecureContext) {
          throw new Error('El acceso con Google requiere HTTPS o localhost.');
        }
        // El navegador envía a Google el hash y conserva el valor que vincula la respuesta.
        const verifier = window.crypto.randomUUID();
        const digest = await window.crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier));
        const nonce = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
        const identity = await loadGoogleLibrary();
        if (!active) return;

        identity.initialize({
          client_id: clientId,
          nonce,
          callback: ({ credential }) => {
            if (active && credential) onCredentialRef.current({ credential, verifier });
          },
        });
        identity.renderButton(button, {
          theme: 'outline',
          size: 'large',
          text: 'signin_with',
          width: Math.min(button.clientWidth, 400),
          locale: 'es-419',
        });
        setStatus('');
      } catch (error) {
        if (active) setStatus(error.message);
      }
    }

    renderButton();
    return () => {
      active = false;
      button.replaceChildren();
    };
  }, [clientId]);

  return <>
    <div ref={buttonRef} className="google-sign-in" inert={disabled}/>
    {status && <p className="small-note" role="status">{status}</p>}
  </>;
}

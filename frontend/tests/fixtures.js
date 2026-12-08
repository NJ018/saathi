export const profile = { preferred_name: 'Dev', age: 27, gender: null, preferred_language: 'english', hindi_address: 'neutral' };

function character(key, name, gender, role, image) {
  return { key, name, gender, role, image, description: `${name} likes keeping conversation easy.`, voice_enabled: key !== 'kabir',
    greetings: { english: `Hello from ${name}`, hindi: `नमस्ते, ${name}`, hinglish: `Namaste from ${name}` } };
}

function category(key, label, color, default_character, characters) {
  return { key, label, color, default_character, characters, description: `${label} conversations`, adults_only: key === 'partner' };
}

export const personas = [
  category('friend', 'Friend', 'lilac', 'aarav', [character('aarav', 'Aarav', 'man', 'Male Friend', 'friend.jpg'), character('meera', 'Meera', 'woman', 'Female Friend', 'meera.webp')]),
  category('sibling', 'Elder Sibling', 'sage', 'ananya', [character('arjun', 'Arjun Bhaiya', 'man', 'Elder Brother', 'arjun.webp'), character('ananya', 'Ananya Didi', 'woman', 'Elder Sister', 'elder-sibling.jpg')]),
  category('parent', 'Parent', 'peach', 'maa', [character('papa', 'Papa', 'man', 'Father', 'papa.webp'), character('maa', 'Maa', 'woman', 'Mother', 'parent.jpg')]),
  category('counsellor', 'Counsellor', 'olive', 'kabir', [character('kabir', 'Kabir', 'man', 'Counsellor', 'counsellor.jpg')]),
  category('partner', 'Partner', 'rose', 'kiara', [character('aditya', 'Aditya', 'man', 'Male Partner', 'aditya.webp'), character('kiara', 'Kiara', 'woman', 'Female Partner', 'partner.jpg')]),
];

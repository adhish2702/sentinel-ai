/** Opens the analyst with a question already typed. The person still sends it. */
export const askLink = (question: string) => `/analyst?ask=${encodeURIComponent(question)}`

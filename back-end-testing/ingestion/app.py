import streamlit as st
import sys
from rag_chain import EnhancedRAGChain

def initialize_rag_chain():
    """Initialize the RAG chain with command line arguments."""
    if len(sys.argv) != 3:
        st.error("Please provide ChromaDB directory and collection name as command line arguments")
        sys.exit(1)
    
    chroma_db_dir = sys.argv[1]
    collection_name = sys.argv[2]
    
    return EnhancedRAGChain(
        collection_name=collection_name,
        chroma_db_path=chroma_db_dir
    )

def main():
    st.title("RAG-powered Q&A System")
    
    # Initialize RAG chain
    if 'rag_chain' not in st.session_state:
        st.session_state.rag_chain = initialize_rag_chain()
    
    # Display conversation history
    if 'messages' not in st.session_state:
        st.session_state.messages = []
    
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
    
    # Chat input
    if prompt := st.chat_input("Ask a question about the content"):
        # Display user message
        with st.chat_message("user"):
            st.markdown(prompt)
        st.session_state.messages.append({"role": "user", "content": prompt})
        
        # Get and display assistant response
        with st.chat_message("assistant"):
            response = st.session_state.rag_chain.get_response(prompt)
            st.markdown(response)
        st.session_state.messages.append({"role": "assistant", "content": response})

if __name__ == "__main__":
    main()